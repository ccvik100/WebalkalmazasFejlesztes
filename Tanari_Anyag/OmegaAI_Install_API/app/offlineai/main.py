"""OmegaAI HTTP v1: hitelesítés, tartós fájlsor, egy AI-worker és SSE.

A /v1 API-t KIZÁRÓLAG a szerveren futó ASP.NET Core API hívhatja.
Az OmegaAI localhoston figyel, nem web-/mobilkliensnek szánt szolgáltatás.
Futási feltétel: pontosan EGY uvicorn worker / egy OmegaAI API-példány.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile, Request
from fastapi.responses import PlainTextResponse, StreamingResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import __version__, engines
from .core import ROOT, api_key, config, ensure_folders, qwen, qwen_stream, status, ffmpeg_path
from .hardware import hardware_report
from . import voice_store, voice_extract
from .atomic_store import atomic_text as _safe_atomic_text

app = FastAPI(title="OmegaAI – központi offline AI REST", version=__version__,
              description="Whisper, pyannote, Qwen: sorosított hangfeldolgozás; valódi progress; SSE.")
# A ThreadPoolExecutor pontosan EGY hangfelvételt enged a modellekhez egyszerre.
executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="omegaai-audio")
# 8 hely a FUTÓ + VÁRAKOZÓ munkáknak. A már kész/hibás feladatok nem foglalnak helyet.
slots = threading.BoundedSemaphore(8)
lock = threading.RLock()
_cancel_events: dict[str, threading.Event] = {}
_submitted: set[str] = set()
# Visszavont VARAKOZO feladatnal a hely azonnal felszabadul,
# akkor sem szabad masodszor release-elni, amikor az executor kesobb atlepi.
_slots_released_early: set[str] = set()
_recovered = False
AUDIO_EXT = {".mp3", ".wav", ".ogg", ".m4a", ".mp4", ".flac", ".aac", ".webm", ".3gp"}
TERMINAL = {"completed", "failed", "canceled"}
STAGE_TIMEOUT_KEYS = {"convert": "convert_timeout_sec", "whisper": "whisper_timeout_sec",
                      "diarization": "diarization_timeout_sec", "summary": "summary_timeout_sec"}
# Az összesített százalék illusztratív, súlyozott STAGE-mérő. A pyannote-nál
# NINCS globális valódi százalék; ott nem növeljük, amíg a szakasz nem fejeződik be.
STAGE_BANDS = {"convert": (1, 8), "whisper": (8, 70),
               "diarization": (70, 85), "summary": (85, 99)}


class ChatBody(BaseModel):
    prompt: str = Field(min_length=1, max_length=20000)


class SummaryBody(BaseModel):
    transcript: str = Field(min_length=1, max_length=90000)
    title: str = Field(default="Megbeszélés", max_length=150)
    started_at: str = Field(default="Nincs megadva", max_length=80)


class SpeakerNames(BaseModel):
    names: dict[str, str]


class PersonInput(BaseModel):
    external_person_id: str | None = None
    name: str = Field(min_length=1, max_length=200)
    organization: str = Field(default='', max_length=250)
    position: str = Field(default='', max_length=250)
    elected_position: str = Field(default='', max_length=250)


class VoiceMatchInput(BaseModel):
    threshold: float = Field(default=0.88, ge=0.80, le=1.0)
    margin: float = Field(default=0.04, ge=0, le=0.30)


class ApproveVoices(BaseModel):
    approved: dict[str, str]
    save_samples: bool = False  # Kizárólag kifejezett jóváhagyás után mentünk biometrikus adatot.
    consent_note: str | None = Field(default=None, max_length=350)


def require_key(x_api_key: str | None = Header(default=None, alias="X-Api-Key")):
    expected = api_key()
    if len(expected) < 40 or x_api_key is None or not secrets.compare_digest(expected, x_api_key):
        raise HTTPException(status_code=401, detail="Hiányzó vagy érvénytelen X-Api-Key.")


def current_owner(x_owner_id: str | None = Header(default=None, alias='X-Owner-Id')) -> str:
    """X-Owner-Id is NOT a secret: only the trusted .NET API may send it with X-Api-Key.
    The generated opaque storage ID is not a tenant ID or secondary credential.
    """
    if not x_owner_id or len(x_owner_id) > 128 or not re.fullmatch(r'[a-zA-Z0-9@._-]+', x_owner_id):
        raise HTTPException(400, detail='Hiányzó vagy érvénytelen belső felhasználóazonosító.')
    return 'p-' + hashlib.sha256(x_owner_id.encode('utf-8')).hexdigest()[:48]


def check_tenant(profile_id: str, x_owner_id: str | None):
    if profile_id != current_owner(x_owner_id):
        raise HTTPException(403, detail='Más felhasználó hangprofilja nem érhető el.')


def guard_job_tenant(job_id: str, x_owner_id: str | None):
    state = job_state(workdir(job_id))
    if state.get('owner_id') != current_owner(x_owner_id):
        raise HTTPException(404, detail='Nincs ilyen saját feldolgozás.')
    return state


def workdir(job_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        raise HTTPException(status_code=404, detail="Ismeretlen azonosító.")
    folder = ROOT / "data" / "jobs" / job_id
    if not folder.is_dir():
        raise HTTPException(status_code=404, detail="Nincs ilyen feladat.")
    return folder


def read_json(folder: Path, filename: str):
    return json.loads((folder / filename).read_text(encoding="utf-8"))


def atomic_write(path: Path, text: str) -> None:
    _safe_atomic_text(path, text)


def write_json(folder: Path, filename: str, value) -> None:
    atomic_write(folder / filename, json.dumps(value, ensure_ascii=False, indent=2))


def patch_job(folder: Path, **changes) -> None:
    with lock:
        state = read_json(folder, "job.json")
        state.update(changes)
        write_json(folder, "job.json", state)


def job_state(folder: Path) -> dict:
    with lock:
        return read_json(folder, "job.json")


def jobs_snapshot() -> list[dict]:
    """Az állapotot azonosítóhoz kötött lemezes job.json fájlokból olvassuk.

    A sor minden felvételét külön tároljuk; nem keverednek össze eredmények.
    """
    result = []
    for file in (ROOT / "data" / "jobs").glob("*/job.json"):
        try:
            result.append(read_json(file.parent, "job.json"))
        except (ValueError, OSError):
            continue
    # Az új munkák sorrendjét a submit alatt kiosztott tartós enqueue_order adja,
    # nem egy fájlírás időpontja (párhuzamos feltöltéskor eltérhet az indítás sorrendje).
    # A régi, számláló nélküli munkák helyét a régi created_at sorrend alapján tartjuk meg.
    return sorted(result, key=lambda j: (
        0 if j.get("enqueue_order") is None else 1,
        j.get("created_at_utc", "") if j.get("enqueue_order") is None else j["enqueue_order"],
        j.get("id", "")))


def all_jobs_snapshot() -> list[dict]:
    jobs = jobs_snapshot()
    for file in (ROOT / 'data' / 'profiles').glob('*/enrollments/*/job.json'):
        try:
            jobs.append(read_json(file.parent, 'job.json'))
        except (OSError, ValueError):
            continue
    return sorted(jobs, key=lambda j: (
        0 if j.get('enqueue_order') is None else 1,
        j.get('created_at_utc', '') if j.get('enqueue_order') is None else j['enqueue_order'],
        j.get('id', '')))


def queue_snapshot() -> dict:
    jobs = all_jobs_snapshot()
    active = [j for j in jobs if j.get("status") == "running"]
    waiting = [j for j in jobs if j.get("status") == "queued"]
    return {"active_job_id": active[0]["id"] if active else None,
            "active_jobs": len(active), "queued_jobs": len(waiting),
            "capacity": 8, "max_parallel_audio_jobs": 1,
            "waiting_ids": [j["id"] for j in waiting],
            "note": "Egyidejű feltöltés megengedett, tényleges AI-munka egyszerre csak egy feladathoz."}


def enriched_job(job_id: str) -> dict:
    """Visszaadja az egyéni feladat állapotát és a FELADAT ELŐTT állók számát.

    A queue_position a várakozók közti, 1-től induló pozíció (régi klienseknek).
    A jobs_ahead viszont az összes ELŐTTE levő munkát számolja, a futót is.
    Például 1 running + 1 queued előtte -> jobs_ahead=2, position_overall=3.
    Az állapot pillanatkép; indulás/befejezés pillanatában az érték megváltozhat.
    """
    state = job_state(workdir(job_id))
    current_status = state.get("status")
    # Régebbi feladatoknál a lemezen szereplő flags elavulhatott.
    # A valódi állományok alapján adunk megbízható folytathatóságot.
    folder = workdir(job_id)
    state['has_transcript'] = (folder / 'transcript.txt').is_file()
    state['has_summary'] = (folder / 'summary.txt').is_file()
    if current_status in TERMINAL:
        state['summary_resume_available'] = state['has_transcript'] and not state['has_summary']
    if current_status == "queued":
        snapshot = queue_snapshot()
        pending = snapshot["waiting_ids"]
        waiting_ahead = pending.index(job_id) if job_id in pending else None
        active_ahead = snapshot["active_jobs"]
        # Ha a feltöltés közben épp átmenet történt, ne állítsunk be hamis pozíciót.
        jobs_ahead = waiting_ahead + active_ahead if waiting_ahead is not None else None
        state["queue_position"] = waiting_ahead + 1 if waiting_ahead is not None else None
        state["queue_ahead"] = waiting_ahead  # v1.5 kompatibilis: CSAK várakozók
        state["waiting_ahead"] = waiting_ahead
        state["jobs_ahead"] = jobs_ahead  # a felhasználói kijelzésben EZ használandó
        state["queue_position_overall"] = jobs_ahead + 1 if jobs_ahead is not None else None
        state["active_jobs"] = active_ahead
        state["total_waiting_jobs"] = snapshot["queued_jobs"]
        if jobs_ahead is not None:
            state["queue_message"] = (f"Sorban áll: {jobs_ahead} feldolgozás van előtted."
                                      if jobs_ahead else "A következő induló feldolgozás a tiéd.")
        else:
            state["queue_message"] = "A sor pillanatnyi állapota változik; lekérdezés megismételhető."
    elif current_status == "running":
        state.update(queue_position=None, queue_ahead=None, waiting_ahead=0,
                     jobs_ahead=0, queue_position_overall=1, active_jobs=1,
                     total_waiting_jobs=None, queue_message="A te hanganyagodat dolgozzuk fel.")
    else:
        state.update(queue_position=None, queue_ahead=None, waiting_ahead=None,
                     jobs_ahead=None, queue_position_overall=None, active_jobs=None,
                     total_waiting_jobs=None, queue_message=None)
    return state


def percent_from_event(stage: str, event: dict) -> int | None:
    """A Whisper-arány a ténylegesen végigszámolt hangmásodperceken alapul.

    A pyannote belső progress lépésenként ismert, de az egész pipeline
    időigénye nem, így nem számítunk belőle kitalált teljes százalékot.
    """
    if stage == "diarization" or stage not in STAGE_BANDS:
        return None
    fraction = event.get("percent")
    if not isinstance(fraction, (int, float)) or not 0 <= fraction <= 100:
        return None
    low, high = STAGE_BANDS[stage]
    return round(low + (high - low) * fraction / 100)


def _terminate_child(child) -> None:
    if child.poll() is not None:
        return
    child.terminate()
    try:
        child.wait(timeout=5)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait(timeout=5)


def launch_worker(job_id: str, audio_name: str, diarize: bool, summarize: bool,
                  cancel_event: threading.Event, summary_only: bool = False) -> None:
    """Külön megszakítható Python-gyermekfolyamat, átlátható JSONL státuszokkal.

    A modell számolhat percekig egy chunkon: a watchdog 2 mp-enként
    ellenőrzi az időkeretet és a cancel gombot, ezért nem fagy az API.
    """
    folder = ROOT / "data" / "jobs" / job_id
    cfg = config()
    cmd = [sys.executable, "-u", "-m", "offlineai.worker", "--job-id", job_id]
    if summary_only:
        cmd.append("--summary-only")
    else:
        cmd.extend(["--audio", audio_name])
        if diarize:
            cmd.append("--diarize")
        if summarize:
            cmd.append("--summarize")
    environment = os.environ.copy()
    environment.update({"OFFLINEAI_HOME": str(ROOT), "HF_HUB_OFFLINE": "1",
                        "TRANSFORMERS_OFFLINE": "1", "HF_DATASETS_OFFLINE": "1",
                        "PYTHONPATH": str(ROOT / "app"), "OLLAMA_NO_CLOUD": "1",
                        # A Windows pipe alapértelmezett cp125x kódolása helyett
                        # a worker stdout/stderr UTF-8. A worker JSONL-emittere
                        # emellett ASCII-safe JSON-t küld, kettős védelemként.
                        "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8:backslashreplace",
                        "PYTHONUNBUFFERED": "1"})
    events: queue.Queue[dict] = queue.Queue()
    logfile = folder / "worker.stderr.log"
    started = time.monotonic()
    stage_started = started
    last_activity = started
    stage = "starting"
    last_report = 0.0
    last_token_report = 0.0
    completed = False
    last_error = ""
    with logfile.open("a", encoding="utf-8") as stderr:
        child = subprocess.Popen(cmd, cwd=str(ROOT), env=environment, stdout=subprocess.PIPE,
                                 stderr=stderr, text=True, encoding="utf-8", errors="replace", bufsize=1)

        def read_stdout():
            try:
                for raw in child.stdout:
                    try:
                        events.put(json.loads(raw))
                    except ValueError:
                        events.put({"event": "error", "message": "Sérült JSON worker-esemény"})
            finally:
                events.put({"event": "_closed"})

        reader = threading.Thread(target=read_stdout, daemon=True, name="omega-worker-reader")
        reader.start()
        try:
            while True:
                now = time.monotonic()
                elapsed = now - started
                stage_elapsed = now - stage_started
                if cancel_event.is_set():
                    raise InterruptedError("A feladatot felhasználói kérésre leállítottuk.")
                if elapsed > float(cfg["job_timeout_sec"]):
                    raise TimeoutError(f"Teljes feladat időtúllépés: {elapsed:.0f} másodperc.")
                key = STAGE_TIMEOUT_KEYS.get(stage)
                # A teljes munkaszakasz hosszú lehet. Itt csak a tényleges
                # aktivitás hiányát mérjük: egy kész Qwen-rész vagy token
                # lenullázza az inaktivitási órát, a teljes job-időkorlát megmarad.
                # A Qwen HTTP stream a modell betöltése / prefill során hosszú
                # ideig nem küld tokent. A szülő watchdog ne ölje meg előbb,
                # mint a gyermek saját, hosszú összesítési socket-timeoutja.
                stage_idle_limit = float(cfg[key]) if key is not None else None
                if stage == 'summary' and stage_idle_limit is not None:
                    stage_idle_limit = max(stage_idle_limit, 3690.0,
                                           float(cfg.get('qwen_idle_timeout_sec', 1800)) + 90.0)
                if stage_idle_limit is not None and now - last_activity > stage_idle_limit:
                    raise TimeoutError(f"{stage} szakasz inaktivitási időtúllépés: "
                                       f"{now - last_activity:.0f} mp. Napló: {logfile}")
                if now - last_report >= 2.0:
                    current = job_state(folder)
                    changes = {"elapsed_sec": round(elapsed), "stage_elapsed_sec": round(stage_elapsed),
                               "worker_pid": child.pid, "last_heartbeat_utc": datetime.now(timezone.utc).isoformat()}
                    since_progress = current.get("last_progress_monotonic_sec")
                    if isinstance(since_progress, (int, float)):
                        # Csak azt jelezzük, ha a worker az utóbbi időben nem jelentett előrelépést.
                        changes["waiting_for_model"] = (elapsed - since_progress > float(cfg["stall_warning_sec"]))
                    patch_job(folder, **changes)
                    last_report = now
                try:
                    event = events.get(timeout=0.6)
                except queue.Empty:
                    if child.poll() is not None and events.empty():
                        break
                    continue
                kind = event.get("event")
                if kind == "_closed":
                    break
                if kind == "error":
                    last_error = str(event.get("message", "Ismeretlen worker hiba"))[:900]
                    continue
                if kind == "done":
                    completed = True
                    continue
                if kind == "transcript_done":
                    patch_job(folder, has_transcript=True, message="Átirat elkészült")
                    continue
                if kind == "summary_done":
                    patch_job(folder, has_summary=True, summary_generated_chars=int(event.get("chars", 0)),
                              message="Qwen összesítő elkészült")
                    continue
                if kind == "summary_token":
                    last_activity = now
                    # A child delta-fájlt 0.2 mp-enként írja. Nem írjuk át a job.json-t
                    # minden tokennél, mert a sok I/O maga lassítaná a Qwent.
                    if now-last_token_report >= 0.3:
                        patch_job(folder, summary_generated_chars=int(event.get("chars", 0)),
                                  message="Qwen folyamatosan generálja az összesítőt")
                        last_token_report = now
                    continue
                if kind in {"stage", "progress"}:
                    last_activity = now
                    received = str(event.get("stage", stage))
                    if received in STAGE_TIMEOUT_KEYS and received != stage:
                        stage, stage_started = received, time.monotonic()
                    state = {"stage": received, "stage_detail": str(event.get("detail", ""))[:300],
                             "stage_percent": event.get("percent"),
                             "message": str(event.get("detail", "Feldolgozás"))[:250],
                             "last_progress_utc": datetime.now(timezone.utc).isoformat(),
                             "last_progress_monotonic_sec": round(elapsed, 2),
                             "waiting_for_model": False}
                    for field in ("completed_seconds", "total_seconds", "chunks_completed", "chunks_total",
                                  "stage_units_completed", "stage_units_total", "device", "speaker_turns"):
                        if field in event:
                            state[field] = event[field]
                    if received == "summary" and kind == "progress":
                        state["summary_steps_completed"] = event.get("stage_units_completed")
                        state["summary_steps_total"] = event.get("stage_units_total")
                        state["summary_resume_available"] = True
                    # diarization stage_percent kizárólag AKTUÁLIS belső művelet számlálója.
                    if received == "diarization" and isinstance(event.get("stage_units_total"), (int, float)):
                        total = event["stage_units_total"]
                        done = event.get("stage_units_completed")
                        state["stage_percent"] = round(100 * done / total, 2) if total and isinstance(done, (int, float)) else None
                    overall = percent_from_event(received, event)
                    if received == "whisper_done":
                        overall = STAGE_BANDS["whisper"][1]
                    elif received == "diarization_done":
                        overall = STAGE_BANDS["diarization"][1]
                    # A valódi Qwen-lépésszámláló 85 és 99 közötti,
                    # szemléltető teljes előrehaladássá alakul.
                    if overall is not None:
                        state["progress"] = max(job_state(folder).get("progress", 0), overall)
                    patch_job(folder, **state)
            code = child.wait(timeout=10)
            if code != 0 or not completed:
                # A worker uzenete mar tartalmazhatja a RuntimeError tipust.
                # A szulo es a job-status ne kettozze meg a hiba nevét.
                clean_error = last_error.removeprefix('RuntimeError: ')
                raise RuntimeError(clean_error or f"Worker hibával kilépett ({code}). Napló: {logfile}")
        finally:
            _terminate_child(child)
            reader.join(timeout=3)


def process_audio(job_id: str, audio_name: str, diarize: bool, summarize: bool):
    folder = ROOT / "data" / "jobs" / job_id
    flag = _cancel_events.setdefault(job_id, threading.Event())
    try:
        # A queued -> running valtas a cancel kezelessel azonos zar alatt tortenik.
        # Igy a ket muvelet nem irhatja felul egymas allapotat.
        with lock:
            if flag.is_set() or job_state(folder)["status"] == "canceled":
                return
            patch_job(folder, status="running", progress=1, stage="starting", stage_percent=None,
                      started_processing_utc=datetime.now(timezone.utc).isoformat(),
                      message="AI feldolgozás elindult")
        # A Whisper és a pyannote külön gyermekfolyamatban fut. Amikor az
        # átirat elkészült, kilép: így nem tartja fogva a memóriát, amíg
        # az Ollama Qwen CPU-n külön folyamatban összesít.
        launch_worker(job_id, audio_name, diarize, False, flag)
        if summarize:
            launch_worker(job_id, '', False, True, flag, summary_only=True)
        patch_job(folder, status="completed", progress=100, stage="completed", stage_percent=100,
                  summary_resume_available=False,
                  has_transcript=(folder / "transcript.txt").is_file(),
                  has_summary=(folder / "summary.txt").is_file(),
                  finished_at_utc=datetime.now(timezone.utc).isoformat(), message="Feldolgozás kész")
    except InterruptedError as exc:
        patch_job(folder, status="canceled", stage="canceled", message=str(exc),
                  summary_resume_available=(folder / "transcript.txt").is_file(),
                  finished_at_utc=datetime.now(timezone.utc).isoformat())
    except Exception as exc:
        patch_job(folder, status="failed", stage="failed", message=f"{type(exc).__name__}: {exc}"[:1000],
                  summary_resume_available=(folder / "transcript.txt").is_file(),
                  has_transcript=(folder / "transcript.txt").is_file(),
                  finished_at_utc=datetime.now(timezone.utc).isoformat())
    finally:
        (folder / "working.wav").unlink(missing_ok=True)
        with lock:
            _cancel_events.pop(job_id, None)
            _submitted.discard(job_id)
            was_released_early = job_id in _slots_released_early
            _slots_released_early.discard(job_id)
            if not was_released_early:
                slots.release()



def process_summary_only(job_id: str):
    """Sorban futó Qwen-folytatás; korábbi hangmodellek nem indulnak újra."""
    folder = ROOT / 'data' / 'jobs' / job_id
    flag = _cancel_events.setdefault(job_id, threading.Event())
    try:
        with lock:
            if flag.is_set() or job_state(folder)['status'] == 'canceled':
                return
            patch_job(folder, status='running', stage='summary', progress=max(85, job_state(folder).get('progress', 85)),
                      started_processing_utc=datetime.now(timezone.utc).isoformat(),
                      message='Kizárólag a Qwen-összesítő folytatása', summary_resume_available=True)
        launch_worker(job_id, '', False, True, flag, summary_only=True)
        if not (folder / 'summary.txt').is_file():
            raise RuntimeError('A Qwen nem készítette el a végleges összesítőt.')
        patch_job(folder, status='completed', progress=100, stage='completed', stage_percent=100,
                  has_summary=True, has_transcript=True, summary_resume_available=False,
                  finished_at_utc=datetime.now(timezone.utc).isoformat(),
                  message='Az összesítő folytatásból elkészült; a hangfeldolgozást nem ismételtük meg.')
    except InterruptedError as exc:
        patch_job(folder, status='canceled', stage='canceled', message=str(exc),
                  summary_resume_available=True, finished_at_utc=datetime.now(timezone.utc).isoformat())
    except Exception as exc:
        patch_job(folder, status='failed', stage='summary_paused',
                  message=f'{type(exc).__name__}: {exc}'[:1000], summary_resume_available=True,
                  finished_at_utc=datetime.now(timezone.utc).isoformat())
    finally:
        with lock:
            _cancel_events.pop(job_id, None)
            _submitted.discard(job_id)
            was_released_early = job_id in _slots_released_early
            _slots_released_early.discard(job_id)
            if not was_released_early:
                slots.release()


def _submit_summary(job_id: str) -> None:
    """Ugyanazt az egyetlen AI-feldolgozós sort használja, mint a feltöltés."""
    with lock:
        if job_id in _submitted:
            return
        folder = ROOT / 'data' / 'jobs' / job_id
        previous = [int(j['enqueue_order']) for j in all_jobs_snapshot()
                    if isinstance(j.get('enqueue_order'), int)]
        patch_job(folder, enqueue_order=max(previous, default=0)+1)
        _submitted.add(job_id)
        _cancel_events[job_id] = threading.Event()
        try:
            executor.submit(process_summary_only, job_id)
        except Exception:
            _submitted.discard(job_id)
            _cancel_events.pop(job_id, None)
            raise


def _submit(job_id: str, audio_name: str, diarize: bool, summarize: bool) -> None:
    # A kiosztott sorindex és az executorba beállítás EGY kritikus szakaszban fut.
    # Ez biztosítja, hogy a külső /jobs/{id} sorpozíció egyezzen a valódi futási renddel.
    with lock:
        if job_id in _submitted:
            return
        folder = ROOT / "data" / "jobs" / job_id
        state = job_state(folder)
        if state.get("enqueue_order") is None:
            previous = [int(j["enqueue_order"]) for j in all_jobs_snapshot()
                        if isinstance(j.get("enqueue_order"), int)]
            patch_job(folder, enqueue_order=max(previous, default=0) + 1)
        _submitted.add(job_id)
        _cancel_events.setdefault(job_id, threading.Event())
        try:
            executor.submit(process_audio, job_id, audio_name, diarize, summarize)
        except Exception:
            _submitted.discard(job_id)
            _cancel_events.pop(job_id, None)
            raise


def _recover_jobs() -> None:
    """Újraindításkor a várakozókat ismét sorba tesszük; a futót nem folytatjuk félig."""
    global _recovered
    with lock:
        if _recovered:
            return
        _recovered = True
        for state in all_jobs_snapshot():
            if state.get('kind') == 'voice_enrollment':
                folder = voice_enrollment_folder(state['profile_id'], state['id'])
                if state.get('status') == 'running':
                    patch_job(folder, status='failed', stage='interrupted',
                              message='A gép leállt hangminta-bejegyzés közben; töltsd fel újra.')
                elif state.get('status') == 'queued':
                    # A hangminta-újraküldéshez ellenőrizhető jóváhagyás szükséges.
                    patch_job(folder, status='failed', stage='interrupted',
                              message='A szolgáltatás újraindult; a hangminta ismételt jóváhagyása szükséges.')
                continue
            folder = ROOT / "data" / "jobs" / state["id"]
            if state.get("status") == "running":
                has_transcript = (folder / 'transcript.txt').is_file()
                patch_job(folder, status="failed", stage="interrupted",
                          summary_resume_available=has_transcript,
                          message=("A szolgáltatás leállt; POST /v1/jobs/{id}/resume-summary hívással "
                                   "folytatható a Qwen az átirat újragenerálása nélkül."
                                   if has_transcript else "Az átirat nem készült el; új hangfeldolgozás szükséges."))
            elif state.get("status") == "queued":
                audio_name = str(state.get("audio_name", ""))
                if state.get('job_mode') == 'summary_only':
                    if not (folder / 'transcript.txt').is_file():
                        patch_job(folder, status='failed', message='Folytatáshoz hiányzik az átirat')
                        continue
                    if not slots.acquire(blocking=False):
                        patch_job(folder, status='failed', summary_resume_available=True,
                                  message='Újraindítás után a várakozó sor kapacitása megtelt')
                        continue
                    _submit_summary(state['id'])
                else:
                    if not (folder / audio_name).is_file():
                        patch_job(folder, status="failed", message="Sorba állított hangfájl nem található")
                        continue
                    if not slots.acquire(blocking=False):
                        patch_job(folder, status="failed", message="Újraindítás után a várakozó sor kapacitása megtelt")
                        continue
                    _submit(state["id"], audio_name, bool(state.get("diarization_requested")),
                            bool(state.get("summary_requested")))


def _sse(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _sse_response(generator):
    return StreamingResponse(generator, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


def _qwen_sse(prompt: str):
    try:
        yield _sse("start", {"model": config()["qwen_model"]})
        for token in qwen_stream(prompt):
            yield _sse("token", {"delta": token})
        yield _sse("done", {"ok": True})
    except Exception as exc:
        yield _sse("error", {"message": str(exc)[:500]})


@app.on_event("startup")
def startup():
    ensure_folders()
    _recover_jobs()


@app.get("/", tags=["Állapot"])
def root():
    return {"service": "OmegaAI", "api_version": "v1", "swagger": "/docs"}


@app.get("/health/live", tags=["Állapot"])
def health():
    return {"status": "running", "version": __version__, "note": "Nem modellteszt."}


@app.get("/v1/health/ready", dependencies=[Depends(require_key)], tags=["Állapot"])
def health_ready():
    return status()


@app.get("/v1/models", dependencies=[Depends(require_key)], tags=["Állapot"])
def models():
    return status()


@app.get("/v1/hardware", dependencies=[Depends(require_key)], tags=["Állapot"])
def hardware():
    return hardware_report()


@app.get("/v1/queue", dependencies=[Depends(require_key)], tags=["Feladatsor"])
def queue_overview():
    return queue_snapshot()


@app.post("/v1/chat", dependencies=[Depends(require_key)], tags=["Szöveg"])
async def chat(body: ChatBody):
    try:
        return {"model": config()["qwen_model"], "answer": await run_in_threadpool(qwen, body.prompt)}
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/v1/chat/stream", dependencies=[Depends(require_key)], tags=["Szöveg"])
def chat_stream(body: ChatBody):
    """POST + X-Api-Key. SSE-t HttpClient/fetch streaming API-val olvass; EventSource GET nem jó."""
    return _sse_response(_qwen_sse(body.prompt))


@app.post("/v1/summaries", dependencies=[Depends(require_key)], tags=["Szöveg"])
async def summarize(body: SummaryBody):
    try:
        answer = await run_in_threadpool(engines.summary, body.transcript, body.title, body.started_at)
        return {"summary": answer}
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/v1/summaries/stream", dependencies=[Depends(require_key)], tags=["Szöveg"])
def summarize_stream(body: SummaryBody):
    """Hosszú átirat részösszesítője stage eseményként, végső szöveg tokenenként érkezik."""
    def generate():
        updates: queue.Queue[tuple[str, dict]] = queue.Queue(maxsize=1000)
        def work():
            try:
                answer = engines.summary(body.transcript, body.title, body.started_at,
                    on_progress=lambda label, n, count: updates.put(("stage", {"step": label, "done": n, "total": count})),
                    on_token=lambda delta: updates.put(("token", {"delta": delta})))
                updates.put(("done", {"ok": True, "length": len(answer)}))
            except Exception as exc:
                updates.put(("error", {"message": str(exc)[:500]}))
        threading.Thread(target=work, daemon=True).start()
        yield _sse("start", {"model": config()["qwen_model"]})
        while True:
            try:
                kind, message = updates.get(timeout=15)
            except queue.Empty:
                yield ": alive\n\n"
                continue
            yield _sse(kind, message)
            if kind in ("done", "error"):
                return
    return _sse_response(generate())


@app.post("/v1/audio/jobs", status_code=202, dependencies=[Depends(require_key)], tags=["Hang"])
async def new_audio(audio: UploadFile = File(...), title: str = Form("Megbeszélés"),
                    started_at: str = Form("Nincs megadva"),
                    diarize: bool = Form(False), summarize: bool = Form(True),
                    x_owner_id: str | None = Header(default=None, alias='X-Owner-Id')):
    owner_id = current_owner(x_owner_id)
    suffix = Path(audio.filename or "").suffix.lower()
    if suffix not in AUDIO_EXT:
        raise HTTPException(status_code=400, detail="Nem támogatott hangkiterjesztés")
    if not title.strip() or len(title) > 150 or len(started_at) > 80:
        raise HTTPException(status_code=400, detail="Hibás cím vagy dátum")
    if not slots.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="A központi sor megtelt; próbáld újra később.")
    folder = None
    try:
        job_id = uuid4().hex
        folder = ROOT / "data" / "jobs" / job_id
        folder.mkdir(parents=True, exist_ok=False)
        name = "audio" + suffix
        limit = int(config()["max_audio_mb"]) * 1024 * 1024
        size = 0
        with (folder / name).open("wb") as out:
            while data := await audio.read(1024 * 1024):
                size += len(data)
                if size > limit:
                    raise HTTPException(status_code=413, detail="A hangfájl túl nagy.")
                out.write(data)
        if not size:
            raise HTTPException(status_code=400, detail="Üres hangfájl")
        write_json(folder, "job.json", {
            "id": job_id, "status": "queued", "stage": "queued", "progress": 0,
            "stage_percent": None, "stage_detail": "A feltöltés kész, feldolgozásra vár",
            "message": "Sorban áll", "audio_name": name, "bytes": size,
            "title": title.strip(), "started_at": started_at, "owner_id": owner_id,
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "original_filename": Path(audio.filename or "").name,
            "diarization_requested": diarize, "summary_requested": summarize,
            "job_mode": 'audio', "summary_resume_available": False,
            "has_transcript": False, "has_summary": False,
            "completed_seconds": 0, "total_seconds": None,
            "chunks_completed": 0, "chunks_total": None,
            "stage_units_completed": None, "stage_units_total": None,
            "device": None, "elapsed_sec": 0,
        })
        _submit(job_id, name, diarize, summarize)
        current = enriched_job(job_id)
        return {"id": job_id, "status": current["status"],
                "poll_url": f"/v1/jobs/{job_id}", "events_url": f"/v1/jobs/{job_id}/events",
                "queue_position": current["queue_position"],
                "jobs_ahead": current["jobs_ahead"],
                "queue_position_overall": current["queue_position_overall"],
                "queue_message": current["queue_message"]}
    except Exception:
        slots.release()
        if folder and folder.is_dir():
            import shutil
            shutil.rmtree(folder, ignore_errors=True)
        raise
    finally:
        await audio.close()


@app.get("/v1/jobs/{job_id}", dependencies=[Depends(require_key)], tags=["Feladatsor"])
def get_job(job_id: str, x_owner_id: str | None = Header(default=None, alias='X-Owner-Id')):
    guard_job_tenant(job_id, x_owner_id)
    return enriched_job(job_id)


@app.post("/v1/jobs/{job_id}/cancel", dependencies=[Depends(require_key)], tags=["Feladatsor"])
def cancel_job(job_id: str, x_owner_id: str | None = Header(default=None, alias='X-Owner-Id')):
    guard_job_tenant(job_id, x_owner_id)
    folder = workdir(job_id)
    current = job_state(folder)
    if current["status"] in TERMINAL:
        return {"id": job_id, "status": current["status"], "already_finished": True}
    with lock:
        flag = _cancel_events.get(job_id)
        if flag:
            flag.set()
        if current["status"] == "queued":
            patch_job(folder, status="canceled", stage="canceled", message="Várakozó munka visszavonva")
            # A felvetel mar nem fog AI-eroforrast igenyelni. Az uj feltoltes
            # azonnal elfoglalhatja a felszabadult sorhelyet; az executorban
            # meg jelen levo fuggvenyhivas kesobb nem szabadithatja fel ujra.
            if job_id not in _slots_released_early:
                _slots_released_early.add(job_id)
                slots.release()
    return {"id": job_id, "status": "cancel_requested" if current["status"] == "running" else "canceled"}


@app.get("/v1/jobs/{job_id}/events", dependencies=[Depends(require_key)], tags=["Feladatsor"])
async def job_events(job_id: str, x_owner_id: str | None = Header(default=None, alias='X-Owner-Id')):
    guard_job_tenant(job_id, x_owner_id)
    folder = workdir(job_id)
    async def stream():
        last = None
        last_text = ''
        chars_sent = 0
        while True:
            current = enriched_job(job_id)
            relevant = {k: v for k, v in current.items() if k not in
                        ("original_filename", "title", "started_at", "created_at_utc")}
            encoded = json.dumps(relevant, ensure_ascii=False, sort_keys=True)
            if encoded != last:
                yield _sse("progress", relevant)
                last = encoded
            filename = folder / "summary.partial.txt"
            if not filename.is_file():
                filename = folder / "summary.txt"
            if filename.is_file():
                text = filename.read_text(encoding="utf-8")
                # A checkpoint újrafelhasználása és a félbemaradt szakasz
                # újragenerálása átrendezheti az előnézetet. Ilyenkor a kliens
                # teljes szövegfrissítést kap, nem hibás részstringet.
                if not text.startswith(last_text):
                    yield _sse('summary_snapshot', {'text': text})
                    chars_sent = len(text)
                elif len(text) > chars_sent:
                    yield _sse("token", {"delta": text[chars_sent:]})
                    chars_sent = len(text)
                last_text = text
            if current["status"] in TERMINAL:
                yield _sse("done", {"status": current["status"], "message": current.get("message")})
                return
            await asyncio.sleep(0.8)
    return _sse_response(stream())


@app.get("/v1/jobs/{job_id}/transcript", dependencies=[Depends(require_key)],
         response_class=PlainTextResponse, tags=["Hang"])
def transcript(job_id: str, x_owner_id: str | None = Header(default=None, alias='X-Owner-Id')):
    guard_job_tenant(job_id, x_owner_id)
    path = workdir(job_id) / "transcript.txt"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Az átirat még nincs kész.")
    return path.read_text(encoding="utf-8")


def _media_source(folder: Path) -> Path:
    state = job_state(folder)
    name = Path(str(state.get('audio_name') or '')).name
    candidate = folder / name
    if not name or not candidate.is_file() or not candidate.resolve().is_relative_to(folder.resolve()):
        raise HTTPException(404, detail='Az eredeti hangfájl nem található.')
    return candidate


def _clip_bytes(folder: Path, start: float, end: float, *, max_sec: float = 25) -> bytes:
    import math
    if not all(math.isfinite(v) for v in [start, end]) or start < 0 or not .25 <= end - start <= max_sec:
        raise HTTPException(400, detail='Érvénytelen hangszakasz-időtartam.')
    binary = ffmpeg_path()
    if not binary:
        raise HTTPException(503, detail='FFmpeg nem található a hangrészlet lejátszásához.')
    cmd = [binary, '-hide_banner', '-loglevel', 'error', '-nostdin', '-ss', f'{start:.3f}',
           '-i', str(_media_source(folder)), '-t', f'{end-start:.3f}', '-ac', '1',
           '-ar', '16000', '-f', 'wav', 'pipe:1']
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=65, check=False)
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(504, detail='A hangrészlet kivágása túl sokáig tartott.') from exc
    if result.returncode or len(result.stdout) < 100:
        raise HTTPException(422, detail='A hangrészlet nem olvasható.')
    if len(result.stdout) > 2_000_000:
        raise HTTPException(413, detail='A hangrészlet túl nagy.')
    return result.stdout


@app.get('/v1/jobs/{job_id}/audio/clip', dependencies=[Depends(require_key)], tags=['Hang'])
def job_audio_clip(job_id: str, start: float, end: float,
                   x_owner_id: str | None = Header(default=None, alias='X-Owner-Id')):
    guard_job_tenant(job_id, x_owner_id)
    folder = workdir(job_id)
    if not (folder / 'segments.json').is_file():
        raise HTTPException(404, detail='Nincs ellenőrizhető beszélőszakasz.')
    segments = read_json(folder, 'segments.json')
    # Nem engedünk tetszőleges hanganyag-lekérdezést: csak az átiratban
    # szereplő időszakasz vagy abból származó rövid részlet hallgatható meg.
    if not any(start >= float(x['start']) - .15 and
               end <= float(x['end']) + .15 for x in segments):
        raise HTTPException(403, detail='Csak a saját beszélőszakasz hallgatható meg.')
    data = _clip_bytes(folder, start, end)
    return Response(data, media_type='audio/wav', headers={'Cache-Control': 'no-store',
                    'X-Content-Type-Options': 'nosniff'})


@app.get('/v1/jobs/{job_id}/speaker-names', dependencies=[Depends(require_key)], tags=['Beszélők'])
def get_speaker_names(job_id: str, x_owner_id: str | None = Header(default=None, alias='X-Owner-Id')):
    guard_job_tenant(job_id, x_owner_id)
    folder = workdir(job_id)
    return read_json(folder, 'speaker-names.json') if (folder / 'speaker-names.json').is_file() else {}


@app.get("/v1/jobs/{job_id}/segments", dependencies=[Depends(require_key)], tags=["Hang"])
def segments(job_id: str, x_owner_id: str | None = Header(default=None, alias='X-Owner-Id')):
    guard_job_tenant(job_id, x_owner_id)
    folder = workdir(job_id)
    if not (folder / "segments.json").is_file():
        raise HTTPException(status_code=404, detail="Beszélőszakasz még nincs kész.")
    return read_json(folder, "segments.json")


@app.get("/v1/jobs/{job_id}/summary", dependencies=[Depends(require_key)],
         response_class=PlainTextResponse, tags=["Hang"])
def get_summary(job_id: str, x_owner_id: str | None = Header(default=None, alias='X-Owner-Id')):
    guard_job_tenant(job_id, x_owner_id)
    file = workdir(job_id) / "summary.txt"
    if not file.is_file():
        raise HTTPException(status_code=404, detail="Összesítő még nincs kész.")
    return file.read_text(encoding="utf-8")


@app.put("/v1/jobs/{job_id}/speaker-names", dependencies=[Depends(require_key)], tags=["Beszélők"])
def speaker_names(job_id: str, body: SpeakerNames,
                  x_owner_id: str | None = Header(default=None, alias='X-Owner-Id')):
    guard_job_tenant(job_id, x_owner_id)
    folder = workdir(job_id)
    if job_state(folder)['status'] not in TERMINAL:
        raise HTTPException(status_code=409, detail='Előbb a beszélőszakaszok elkészülte szükséges.')
    if not (folder / "segments.json").is_file():
        raise HTTPException(status_code=409, detail="Nincs beszélőszakasz.")
    found = read_json(folder, "segments.json")
    allowed = {s["speaker_id"] for s in found}
    if len(body.names) > 50 or any(k not in allowed or not 1 <= len(v.strip()) <= 80
                                  for k, v in body.names.items()):
        raise HTTPException(status_code=400, detail="Érvénytelen beszélőcímke vagy név")
    previous = read_json(folder, 'speaker-names.json') if (folder / 'speaker-names.json').is_file() else {}
    names = {**previous, **body.names}
    write_json(folder, 'speaker-names.json', names)
    atomic_write(folder / 'transcript.txt', engines.transcript_text(found, names))
    (folder / "summary.txt").unlink(missing_ok=True)
    (folder / 'summary-checkpoint.json').unlink(missing_ok=True)
    (folder / 'summary.partial.txt').unlink(missing_ok=True)
    patch_job(folder, has_summary=False, summary_resume_available=True,
              message="Beszélőnevek rögzítve; az összesítő frissítése kérhető.")
    return {"names": names, "transcript_updated": True, "summary_needs_regeneration": True}


def _schedule_summary(job_id: str, x_owner_id: str | None, reset: bool) -> dict:
    """Sorosított, új API-kéréssel újraindítható összesítés."""
    guard_job_tenant(job_id, x_owner_id)
    folder = workdir(job_id)
    with lock:
        old = job_state(folder)
        if old['status'] not in TERMINAL or job_id in _submitted:
            raise HTTPException(409, detail='A feladat még folyamatban van; nem indítható még egyszer.')
        if not (folder / 'transcript.txt').is_file():
            raise HTTPException(409, detail='Nincs kész átirat: a Qwen önállóan nem folytatható.')
        if (folder / 'summary.txt').is_file() and not reset:
            raise HTTPException(409, detail='Az összesítő már kész; csak a regenerate-summary kérhet újragenerálást.')
        if not slots.acquire(blocking=False):
            raise HTTPException(429, detail='A feldolgozási sor megtelt. Próbáld később.')
        try:
            if reset:
                # A megbeszélés szerkesztése után a régi tényjegyzeteket sem szabad
                # használni; az új összesítő a friss, meglévő átiratból készül.
                (folder / 'summary-checkpoint.json').unlink(missing_ok=True)
                (folder / 'summary.partial.txt').unlink(missing_ok=True)
                (folder / 'summary.txt').unlink(missing_ok=True)
            patch_job(folder, status='queued', job_mode='summary_only', stage='summary_queued',
                      stage_detail='Qwen-only folytatás a központi sorban',
                      summary_requested=True, summary_resume_available=True,
                      summary_resume_attempts=int(old.get('summary_resume_attempts', 0)) + 1,
                      has_summary=False, finished_at_utc=None,
                      progress=max(85, min(98, int(old.get('progress', 85)))),
                      message='Az átirat kész, csak a Qwen összesítő várakozik.')
            _submit_summary(job_id)
        except Exception:
            slots.release()
            raise
    result = enriched_job(job_id)
    return {"id": job_id, "status": result['status'], "mode": 'summary_only',
            "jobs_ahead": result['jobs_ahead'], "queue_message": result['queue_message'],
            "poll_url": f'/v1/jobs/{job_id}', "events_url": f'/v1/jobs/{job_id}/events',
            "summary_url": f'/v1/jobs/{job_id}/summary'}


@app.post('/v1/jobs/{job_id}/resume-summary', status_code=202,
          dependencies=[Depends(require_key)], tags=['Hang'])
def resume_summary(job_id: str, x_owner_id: str | None = Header(default=None, alias='X-Owner-Id')):
    """Hibás Qwen-feladat folytatása: nem indít Whisper/pyannote feldolgozást."""
    return _schedule_summary(job_id, x_owner_id, reset=False)


@app.post('/v1/jobs/{job_id}/regenerate-summary', status_code=202,
          dependencies=[Depends(require_key)], tags=['Beszélők'])
def regenerate(job_id: str, x_owner_id: str | None = Header(default=None, alias='X-Owner-Id')):
    """Az összes részösszesítést újragenerálja a már kész (esetleg átnevezett) átiratból."""
    return _schedule_summary(job_id, x_owner_id, reset=True)


@app.post("/v1/voices/enroll", dependencies=[Depends(require_key)], tags=["Hangprofil (jövőbeli)"])
def voice_enroll():
    raise HTTPException(status_code=501, detail="Automatikus személyazonosítás nem része a v1-nek.")


@app.post("/v1/voices/match", dependencies=[Depends(require_key)], tags=["Hangprofil (jövőbeli)"])
def voice_match():
    raise HTTPException(status_code=501, detail="A pyannote beszélőszétválasztás, nem hangprofil-azonosítás.")


# ===== FELHASZNÁLÓNKÉNTI HANGPROFILOK / EGYETLEN X-Api-Key =====
# A REST szolgáltatás nem tart nyilván tenantokat és nem kezel második titkos kulcsot.
# A belső X-Owner-Id fejléc nem hitelesítő kulcs: ezt a .NET API állítja elő
# a cookie-val bejelentkezett felhasználó azonosítójából.

@app.post('/v1/persons', dependencies=[Depends(require_key)], tags=['Hangprofilok'])
def save_person(body: PersonInput,
                x_owner_id: str | None = Header(default=None, alias='X-Owner-Id'), tenant_id: str = Depends(current_owner)):
    check_tenant(tenant_id, x_owner_id)
    try:
        with voice_store.tenant_db(tenant_id) as db:
            return voice_store.upsert_person(db, **body.model_dump())
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@app.get('/v1/persons', dependencies=[Depends(require_key)], tags=['Hangprofilok'])
def people(x_owner_id: str | None = Header(default=None, alias='X-Owner-Id'), tenant_id: str = Depends(current_owner)):
    check_tenant(tenant_id, x_owner_id)
    with voice_store.tenant_db(tenant_id) as db:
        return voice_store.list_people(db)


@app.delete('/v1/persons/{person_id}', dependencies=[Depends(require_key)], tags=['Hangprofilok'])
def delete_person(person_id: str,
                  x_owner_id: str | None = Header(default=None, alias='X-Owner-Id'), tenant_id: str = Depends(current_owner)):
    check_tenant(tenant_id, x_owner_id)
    with voice_store.tenant_db(tenant_id) as db:
        with db:
            removed = db.execute('DELETE FROM persons WHERE id=?', (person_id,)).rowcount
        if not removed:
            raise HTTPException(404, detail='Nincs ilyen személy.')
    return {'deleted': True, 'voice_samples_deleted': True}


def voice_enrollment_folder(tenant_id: str, enrollment_id: str) -> Path:
    if not re.fullmatch(r'[a-f0-9]{32}', enrollment_id):
        raise HTTPException(404, detail='Érvénytelen azonosító.')
    return voice_store.tenant_dir(tenant_id) / 'enrollments' / enrollment_id


def enroll_state(tenant_id: str, enrollment_id: str) -> dict:
    folder = voice_enrollment_folder(tenant_id, enrollment_id)
    if not (folder / 'job.json').is_file():
        raise HTTPException(404, detail='Nincs ilyen hangminta-feldolgozás.')
    state = job_state(folder)
    if state['status'] == 'queued':
        snap = queue_snapshot()
        ahead = snap['waiting_ids'].index(enrollment_id) if enrollment_id in snap['waiting_ids'] else None
        state['jobs_ahead'] = ahead + snap['active_jobs'] if ahead is not None else None
        state['queue_message'] = f"Sorban áll: {state['jobs_ahead']} feldolgozás van előtted." if state['jobs_ahead'] is not None else None
    else:
        state['jobs_ahead'] = 0 if state['status'] == 'running' else None
    return state


def _process_enrollment(tenant_id: str, enrollment_id: str, person_id: str, fname: str,
                        content_type: str, consent_note: str):
    folder = voice_enrollment_folder(tenant_id, enrollment_id)
    audio_path = folder / fname
    try:
        patch_job(folder, status='running', stage='voice_embedding', message='Helyi pyannote hangvektor készül',
                  started_at_utc=datetime.now(timezone.utc).isoformat())
        def on_profile_progress(label, completed, total):
            # Belső pyannote számláló: NEM a teljes időigény százaléka.
            fraction = round(100*completed/total, 1) if total and completed is not None else None
            patch_job(folder, status='running', stage='voice_embedding', step=str(label),
                      stage_percent=fraction, stage_units_completed=completed,
                      stage_units_total=total,
                      message='Hangminta – ' + str(label)[:120])
        vectors, duration = voice_extract.extract_sample(audio_path, on_progress=on_profile_progress)
        with voice_store.tenant_db(tenant_id) as db:
            result = voice_store.store_sample(db, person_id, audio_path.read_bytes(), fname, content_type,
                vectors[voice_store.MODEL], duration, consent_note)
        patch_job(folder, status='completed', stage='completed', progress=100, result=result,
                  message='Hangminta az alkalmazás saját SQLite adatbázisába elmentve.')
    except Exception as exc:
        patch_job(folder, status='failed', stage='failed', message=f'{type(exc).__name__}: {exc}'[:600])
    finally:
        audio_path.unlink(missing_ok=True)
        slots.release()


@app.post('/v1/persons/{person_id}/samples', status_code=202,
          dependencies=[Depends(require_key)], tags=['Hangprofilok'])
async def enroll_voice(person_id: str, audio: UploadFile = File(...),
                       consent_confirmed: bool = Form(...), consent_note: str = Form(...),
                       x_owner_id: str | None = Header(default=None, alias='X-Owner-Id'), tenant_id: str = Depends(current_owner)):
    check_tenant(tenant_id, x_owner_id)
    if not consent_confirmed or not 3 <= len(consent_note.strip()) <= 500:
        raise HTTPException(400, detail='A személy igazolt hozzájárulását és rövid leírását rögzíteni kell.')
    with voice_store.tenant_db(tenant_id) as db:
        try:
            voice_store.person_dict(db, person_id)
        except KeyError:
            raise HTTPException(404, detail='Személy nem található.')
    extension = Path(audio.filename or '').suffix.lower()
    if extension not in {'.wav','.mp3','.flac','.m4a','.ogg'}:
        raise HTTPException(400, detail='Hangminta: WAV, MP3, FLAC, M4A vagy OGG szükséges.')
    if not slots.acquire(blocking=False):
        raise HTTPException(429, detail='A hangfeldolgozási sor megtelt.')
    folder = None
    try:
        enrollment_id = uuid4().hex
        folder = voice_enrollment_folder(tenant_id, enrollment_id)
        folder.mkdir(parents=True, exist_ok=False)
        fname = 'sample'+extension
        size = 0
        with (folder / fname).open('wb') as out:
            while content := await audio.read(1024*1024):
                size += len(content)
                if size > 15*1024*1024:
                    raise HTTPException(413, detail='Legfeljebb 15 MB-os hangminta küldhető.')
                out.write(content)
        if size < 100:
            raise HTTPException(400, detail='A hangminta túl rövid vagy üres.')
        with lock:
            sequence = [int(x['enqueue_order']) for x in all_jobs_snapshot()
                        if isinstance(x.get('enqueue_order'), int)]
            write_json(folder, 'job.json', {'id':enrollment_id,'kind':'voice_enrollment',
                'person_id':person_id,'profile_id':tenant_id,'status':'queued','stage':'queued',
                'progress':0,'message':'Hangminta sorba állítva',
                'enqueue_order':max(sequence, default=0)+1,
                'created_at_utc':datetime.now(timezone.utc).isoformat()})
            executor.submit(_process_enrollment, tenant_id, enrollment_id, person_id, fname,
                            audio.content_type or 'application/octet-stream', consent_note.strip())
        return {**enroll_state(tenant_id, enrollment_id),
                'poll_url':f'/v1/enrollments/{enrollment_id}'}
    except Exception:
        slots.release()
        if folder:
            import shutil
            shutil.rmtree(folder, ignore_errors=True)
        raise
    finally:
        await audio.close()


@app.get('/v1/enrollments/{enrollment_id}', dependencies=[Depends(require_key)], tags=['Hangprofilok'])
def enrollment_status(enrollment_id: str,
                      x_owner_id: str | None = Header(default=None, alias='X-Owner-Id'), tenant_id: str = Depends(current_owner)):
    check_tenant(tenant_id, x_owner_id)
    return enroll_state(tenant_id, enrollment_id)


@app.get('/v1/persons/{person_id}/samples', dependencies=[Depends(require_key)], tags=['Hangprofilok'])
def list_voice_samples(person_id: str,
                       x_owner_id: str | None = Header(default=None, alias='X-Owner-Id'), tenant_id: str = Depends(current_owner)):
    check_tenant(tenant_id, x_owner_id)
    with voice_store.tenant_db(tenant_id) as db:
        try:
            return voice_store.samples(db, person_id)
        except KeyError:
            raise HTTPException(404, detail='Személy nem található.')


@app.get('/v1/persons/{person_id}/samples/{sample_id}/audio',
         dependencies=[Depends(require_key)], tags=['Hangprofilok'])
def sample_audio(person_id: str, sample_id: str,
                 x_owner_id: str | None = Header(default=None, alias='X-Owner-Id'), tenant_id: str = Depends(current_owner)):
    check_tenant(tenant_id, x_owner_id)
    with voice_store.tenant_db(tenant_id) as db:
        row = db.execute('SELECT audio, content_type FROM voice_samples WHERE person_id=? AND sample_id=?',
                         (person_id, sample_id)).fetchone()
        if not row:
            raise HTTPException(404, detail='Nincs ilyen hangminta.')
        return Response(bytes(row['audio']), media_type=row['content_type'],
                        headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})


@app.delete('/v1/persons/{person_id}/samples/{sample_id}',
            dependencies=[Depends(require_key)], tags=['Hangprofilok'])
def remove_voice_sample(person_id: str, sample_id: str,
                        x_owner_id: str | None = Header(default=None, alias='X-Owner-Id'), tenant_id: str = Depends(current_owner)):
    check_tenant(tenant_id, x_owner_id)
    with voice_store.tenant_db(tenant_id) as db:
        try:
            return voice_store.delete_sample(db, person_id, sample_id)
        except KeyError:
            raise HTTPException(404, detail='Nincs ilyen hangminta.')


@app.post('/v1/jobs/{job_id}/match', dependencies=[Depends(require_key)], tags=['Beszélőazonosítás'])
def match_speakers(job_id: str, body: VoiceMatchInput,
                   x_owner_id: str | None = Header(default=None, alias='X-Owner-Id'), tenant_id: str = Depends(current_owner)):
    check_tenant(tenant_id, x_owner_id)
    state = guard_job_tenant(job_id, x_owner_id)
    if state.get('owner_id') != tenant_id:
        raise HTTPException(403, detail='Más alkalmazás hangfeldolgozásához nem férhetsz hozzá.')
    folder = workdir(job_id)
    if state['status'] not in TERMINAL or not (folder / 'speaker-embeddings.json').is_file():
        raise HTTPException(409, detail='Előbb kész, diarizált feladat szükséges (diarize=true).')
    vectors = read_json(folder, 'speaker-embeddings.json')
    with voice_store.tenant_db(tenant_id) as db:
        result = voice_store.match(db, vectors, threshold=body.threshold, margin=body.margin)
    write_json(folder, 'voice-suggestions.json', result)
    return {'job_id':job_id,'speakers':result,
            'requires_human_approval':True,'threshold':body.threshold,'margin':body.margin}


def _enroll_approved_from_job(tenant_id: str, job_id: str, approved: dict, consent_note: str):
    """Serial AI-work-queue; saved speaker clips are real audio/real embeddings.
    Existing samples are preserved and the hard 20-person limit is enforced by SQLite.
    """
    folder = workdir(job_id)
    statefile = folder / 'auto-enrollment.json'
    segments = read_json(folder, 'segments.json')
    progress = {'status': 'running', 'completed': 0, 'stored': 0, 'failed': 0,
                'speaker_count': len(approved), 'errors': []}
    write_json(folder, 'auto-enrollment.json', progress)
    try:
        for speaker, person_id in approved.items():
            # Longest clean segments first; no duplicate exact timestamp ranges.
            candidates = sorted((x for x in segments if x.get('speaker_id') == speaker and
                                 3 <= float(x['end'])-float(x['start']) <= 90),
                                 key=lambda x: -(float(x['end'])-float(x['start'])))
            used = set()
            with voice_store.tenant_db(tenant_id) as db:
                remaining = max(0, 20 - voice_store.person_dict(db, person_id)['sample_count'])
            for part in candidates:
                if remaining <= 0:
                    break
                start = float(part['start']); end = min(float(part['end']), start + 18.0)
                signature = (round(start, 2), round(end, 2))
                if signature in used or end-start < 3:
                    continue
                used.add(signature)
                try:
                    # Clip is decoded to 16K PCM WAV; voice_extract independently
                    # computes a new embedding for THIS segment, never reuses an
                    # aggregate speaker centroid for multiple sample recordings.
                    audio = _clip_bytes(folder, start, end, max_sec=25)
                    with tempfile.TemporaryDirectory(prefix='omegaai-approved-') as td:
                        clipfile = Path(td) / 'clip.wav'
                        clipfile.write_bytes(audio)
                        vectors, duration = voice_extract.extract_sample(clipfile)
                    with voice_store.tenant_db(tenant_id) as db:
                        result = voice_store.store_sample(db, person_id, audio,
                            f'{job_id}_{speaker}_{int(start*1000)}.wav', 'audio/wav',
                            vectors[voice_store.MODEL], duration, consent_note)
                    if not result['reused']:
                        remaining -= 1
                        progress['stored'] += 1
                except Exception as err:
                    progress['failed'] += 1
                    progress['errors'].append(f'{speaker}: {type(err).__name__}: {str(err)[:100]}')
                    progress['errors'] = progress['errors'][-8:]
                finally:
                    progress['completed'] += 1
                    write_json(folder, 'auto-enrollment.json', progress)
        progress['status'] = 'completed_with_errors' if progress['failed'] else 'completed'
    except Exception as err:
        progress['status'] = 'failed'
        progress['errors'].append(f'{type(err).__name__}: {str(err)[:150]}')
    finally:
        write_json(folder, 'auto-enrollment.json', progress)


@app.get('/v1/jobs/{job_id}/auto-enrollment', dependencies=[Depends(require_key)], tags=['Hangprofilok'])
def auto_enrollment_status(job_id: str,
                           x_owner_id: str | None = Header(default=None, alias='X-Owner-Id'), tenant_id: str = Depends(current_owner)):
    check_tenant(tenant_id, x_owner_id)
    state = guard_job_tenant(job_id, x_owner_id)
    if state.get('owner_id') != tenant_id:
        raise HTTPException(403, detail='Nem a saját hangprofiljaid.')
    path = workdir(job_id) / 'auto-enrollment.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {'status':'not_started'}


@app.post('/v1/jobs/{job_id}/approve', dependencies=[Depends(require_key)], tags=['Beszélőazonosítás'])
def approve_speaker_matches(job_id: str, body: ApproveVoices,
                            x_owner_id: str | None = Header(default=None, alias='X-Owner-Id'), tenant_id: str = Depends(current_owner)):
    check_tenant(tenant_id, x_owner_id)
    state = guard_job_tenant(job_id, x_owner_id)
    if state.get('owner_id') != tenant_id:
        raise HTTPException(403, detail='Más alkalmazás adata nem módosítható.')
    folder = workdir(job_id)
    if state['status'] not in TERMINAL or not (folder / 'segments.json').is_file():
        raise HTTPException(409, detail='Befejezett, diarizált feldolgozás szükséges.')
    segments = read_json(folder, 'segments.json')
    allowed = {x['speaker_id'] for x in segments}
    if not body.approved or any(s not in allowed for s in body.approved):
        raise HTTPException(400, detail='Ismeretlen beszélőcímke.')
    with voice_store.tenant_db(tenant_id) as db:
        names = {}
        for speaker, person_id in body.approved.items():
            try:
                names[speaker] = voice_store.person_dict(db, person_id)['name']
            except KeyError:
                raise HTTPException(400, detail='Ismeretlen személyazonosító.')
    if body.save_samples and (not body.consent_note or len(body.consent_note.strip()) < 10):
        raise HTTPException(400, detail='Hangprofil-mentéshez külön hozzájárulási megjegyzés szükséges.')
    result = speaker_names(job_id, SpeakerNames(names=names), x_owner_id=x_owner_id)
    if body.save_samples:
        # Egyetlen workerben, nem a böngésző kérésének időkorlátja alatt dolgozik.
        executor.submit(_enroll_approved_from_job, tenant_id, job_id, body.approved,
                        body.consent_note.strip())
        result['auto_enrollment'] = 'queued'
    else:
        result['auto_enrollment'] = 'not_requested'
    return result


@app.delete('/v1/jobs/{job_id}', dependencies=[Depends(require_key)], tags=['Feladatsor'])
def delete_finished_job(job_id: str,
                        x_owner_id: str | None = Header(default=None, alias='X-Owner-Id')):
    current = guard_job_tenant(job_id, x_owner_id)
    if current.get('status') not in TERMINAL:
        raise HTTPException(409, detail='Futó vagy sorban álló feldolgozás nem törölhető. Előbb cancel szükséges.')
    import shutil
    shutil.rmtree(workdir(job_id))
    return {'deleted':True, 'job_id':job_id, 'audio_and_embeddings_deleted':True}
