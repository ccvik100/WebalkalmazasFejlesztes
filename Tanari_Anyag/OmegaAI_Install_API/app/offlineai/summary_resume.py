"""Újraindítható Qwen-összesítés egy meglévő, kész átiratból.

A Whisper/pyannote eredménye sosem íródik felül. Az összesítést kis,
ellenőrzőponttal lezárt munkalépésekre bontjuk. A befejezett lépések
új API-hívás vagy szerverújraindítás után újrafelhasználhatók.

Az éppen folyó, megszakadt Qwen-munkalépést újra kell generálni (a
fél tokenfolyam folytatása nem garantálható az Ollama /api/generate
állapotmentése nélkül); a KORÁBBI sikeres lépések nem ismétlődnek.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .core import config, qwen_stream
from .prompt_files import load_prompt, render_prompt, fingerprint
from .people_summary import people_only
from . import structured_summary as structured
from .atomic_store import atomic_text as _safe_atomic_text

CHECKPOINT_NAME = 'summary-checkpoint.json'
PARTIAL_NAME = 'summary.partial.txt'
FINAL_NAME = 'summary.txt'
# A részek mérete azért kisebb, mint az előző 9000/16000 karakteres határ,
# hogy a lassú CPU-s Qwen rövidebb, külön visszaállítható munkákat kapjon.
INPUT_PART_CHARS = 4500  # v1.7 történeti ellenőrzőpontokhoz ezt kell megtartani
COMPACT_GROUP_SIZE = 4
COMPACT_UNTIL_ITEMS = 5

# Ezek a címsorok az eredeti OmegaAI jegyzőkönyv-összesítő formáját követik.
SECTIONS = [
    ('ÖSSZEFOGLALÓ', 'instruction_01.txt'),
    ('RÉSZTVEVŐK / EMLÍTETT SZEMÉLYEK', 'instruction_02.txt'),
    ('FŐ TÉMÁK', 'instruction_03.txt'),
    ('MEGHOZOTT DÖNTÉSEK', 'instruction_04.txt'),
    ('FELADATLISTA', 'instruction_05.txt'),
    ('NYITOTT KÉRDÉSEK', 'instruction_06.txt'),
    ('KOCKÁZATOK / FIGYELMEZTETÉSEK', 'instruction_07.txt'),
    ('KÖVETKEZŐ LÉPÉSEK', 'instruction_08.txt'),
]


def _atomic_text(path: Path, content: str):
    _safe_atomic_text(path, content)


def _atomic_json(path: Path, value: dict):
    _atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2))


def _source_key(transcript: str, title: str, started_at: str, prompt_hash: str) -> str:
    return hashlib.sha256(json.dumps([transcript, title, started_at, prompt_hash], ensure_ascii=False).encode('utf-8')).hexdigest()


def _split_transcript(transcript: str, size: int = INPUT_PART_CHARS) -> list[str]:
    """Megőrzi a teljes átiratot; lehetőség szerint a sorvégeknél vág."""
    remaining = transcript.strip()
    chunks = []
    while remaining:
        if len(remaining) <= size:
            chunks.append(remaining)
            break
        end = remaining.rfind('\n', int(size * 0.6), size + 1)
        if end < 0:
            end = remaining.rfind(' ', int(size * 0.75), size + 1)
        if end < 0:
            end = size
        chunks.append(remaining[:end].strip())
        remaining = remaining[end:].lstrip()
    return chunks


def _checkpoint(folder: Path, key: str, desired_chunk_chars: int) -> dict:
    path = folder / CHECKPOINT_NAME
    if path.exists():
        try:
            old = json.loads(path.read_text(encoding='utf-8'))
            if old.get('version') == 1 and old.get('source_sha256') == key and isinstance(old.get('steps'), dict):
                # A v1.7 checkpoint nem tartalmazta a darabméretet. Az akkor
                # elmentett note-0, note-1 stb. pontok 4500 karakterre épültek.
                # Egy új Rackforest-profil NEM rendelhet más átiratrészt hozzájuk.
                old.setdefault('input_part_chars', INPUT_PART_CHARS)
                return old
        except (OSError, ValueError):
            pass
    # Megváltozott név/átirat esetén a régi részeredmények nem használhatók.
    return {'version': 1, 'source_sha256': key, 'steps': {}, 'input_part_chars': desired_chunk_chars, 'updated_at_utc': datetime.now(timezone.utc).isoformat()}


def _render(title: str, started_at: str, transcript: str, section_answers: dict) -> str:
    header = f'# MEGBESZÉLÉS ÖSSZEFOGLALÓ\n\n**{title}**\n\n**Időpont:** {structured.magyar_datum(started_at)}\n'
    formatted = []
    for heading, _ in SECTIONS:
        if heading not in section_answers:
            continue
        body = section_answers[heading].strip()
        if heading == 'RÉSZTVEVŐK / EMLÍTETT SZEMÉLYEK':
            names = people_only(transcript, body)
            body = '\n'.join('- ' + name for name in names) if names else 'Nincs egyértelműen rögzített információ.'
        formatted.append(f'\n## {heading}\n\n{body}\n')
    return header + ''.join(formatted)


def summarize_job(folder: Path, transcript: str, title: str, started_at: str,
                  on_progress: Callable | None = None, on_token: Callable | None = None) -> str:
    """Tartós összesítés; képes ugyanonnan újrakezdeni a következő kész lépéstől.

    Az on_progress(step,done,total) teljes munkalépés-számlálót küld.
    Az on_token(delta) az aktuális élő választ továbbítja a REST SSE-hez.
    """
    if not transcript.strip():
        raise ValueError('Nincs kész átirat, összesítő nem készíthető.')
    folder.mkdir(parents=True, exist_ok=True)
    ckpt_file = folder / CHECKPOINT_NAME
    partial_file = folder / PARTIAL_NAME
    # Promptváltozás = új ellenőrzőpont, így nem marad bent régi utasítás eredménye.
    source_key = _source_key(transcript, title, started_at, fingerprint())
    cfg = config()
    structured_4b = '4b' in str(cfg.get('qwen_model', '')).lower()
    render_mode = structured.FORMAT_ID if structured_4b else 'legacy-text-v2-markdown'
    # A KORÁBBI checkpoint mindig a saját, mentett méretét használja.
    # Új CPU-s feldolgozásnál a 4500 karakteres promtok helyett kisebb
    # részeket kérünk: kevesebb hosszú prefill és kisebb memóriaigény.
    chunk_chars = max(1200, min(2400, int(cfg.get('qwen_summary_chunk_chars', INPUT_PART_CHARS))))
    checkpoint = _checkpoint(folder, source_key, chunk_chars)
    # Régi szöveges szakaszokra nem szabad JSON-ként hivatkozni.
    # A tényjegyzetek és a tömörített jegyzetek maradnak, csak a 8 végső
    # szakaszt generáljuk újra, ha 8B/4B profil között váltottunk.
    previous_mode = checkpoint.get('render_mode', 'legacy-text-v1')
    if previous_mode != render_mode:
        for item in list(checkpoint['steps']):
            if item.startswith('section-'):
                checkpoint['steps'].pop(item, None)
    checkpoint['render_mode'] = render_mode
    _atomic_json(ckpt_file, checkpoint)
    raw_parts = _split_transcript(transcript, size=int(checkpoint['input_part_chars']))
    configured_limit = max(100, min(1200, int(cfg.get('qwen_summary_predict_tokens', 350))))
    json_limit = max(320, min(1800, int(cfg.get('qwen_4b_json_predict_tokens', 750))))
    # A sorozatos csonka JSON ellen strukturált témákat/feladatokat kisebb részekben készítünk.
    # Minden rész külön checkpoint; a végső szakasz determinisztikus egyesítés.
    planned_part_size = 1100
    section_piece_map = {}
    if structured_4b:
        # A szervermodellnél a feladatok/döntések/témák a leghosszabbak.
        # A tényjegyzetek szövegét is bontjuk, nem egy hosszú JSON-t várunk.
        for i in (2, 3, 4, 5, 6, 7):
            if len(transcript) > 0:
                # A tényleges jegyzetek a notes/compact lépés után válnak elérhetővé;
                # a darabokat lent tervezzük, itt csak a jelzőt rögzítjük.
                section_piece_map[i] = True
    retries = max(1, min(2, int(cfg.get('qwen_retry_count', 2))))
    # Rövid átiratnál nincs szükség külön kivonatkészítésre.
    use_notes = len(raw_parts) > 1
    note_count = len(raw_parts) if use_notes else 0
    # A hosszú ülések több száz jegyzete nem férne el a 4096 tokenes
    # kontextusban. A többszintű tömörítés is külön mentett Qwen-lépésekből áll.
    compact_levels = []
    current_count = note_count
    while current_count > COMPACT_UNTIL_ITEMS:
        current_count = (current_count + COMPACT_GROUP_SIZE - 1) // COMPACT_GROUP_SIZE
        compact_levels.append(current_count)
    compact_ids = [f'compact-{level}-{index}'
                   for level, count in enumerate(compact_levels)
                   for index in range(count)]
    steps_total = note_count + len(compact_ids) + len(SECTIONS)
    section_facts = {}

    def notify(label, done):
        if on_progress:
            on_progress(label, done, steps_total)

    def completed_count():
        done = sum(1 for i in range(note_count) if f'note-{i}' in checkpoint['steps'])
        done += sum(1 for step in compact_ids if step in checkpoint['steps'])
        for i in range(len(SECTIONS)):
            final = f'section-{i}' in checkpoint['steps']
            pieces = section_facts.get(i, [])
            if len(pieces) > 1:
                done += sum(1 for j in range(len(pieces)) if f'section-{i}-piece-{j}' in checkpoint['steps'])
                # A komplett szakasz checkpoint nem egy újabb munka, nem számoljuk kétszer.
            else:
                done += int(final)
        return done

    def save_step(step_id: str, output: str):
        checkpoint['steps'][step_id] = output
        checkpoint['updated_at_utc'] = datetime.now(timezone.utc).isoformat()
        _atomic_json(ckpt_file, checkpoint)

    def current_sections():
        return {heading: checkpoint['steps'][f'section-{index}']
                for index, (heading, _) in enumerate(SECTIONS)
                if f'section-{index}' in checkpoint['steps']}

    def render_current():
        if structured_4b:
            return structured.render_markdown(title, started_at, transcript,
                                              current_sections(), [h for h, _ in SECTIONS])
        return _render(title, started_at, transcript, current_sections())

    def generate_one(step_id: str, prompt: str, limit: int, label: str, *, json_section: int | None = None):
        """Befejezett munkalépést nem ismétel. Átmeneti Ollama-hibát max. kétszer próbál."""
        if step_id in checkpoint['steps']:
            notify(label + ' (korábbi mentés)', completed_count())
            return checkpoint['steps'][step_id]
        for attempt in range(retries + 1):
            notify(label if attempt == 0 else f'{label} – újrapróbálás {attempt}/{retries}', completed_count())
            pieces = []
            previous_flush = 0.0
            try:
                # A 4B JSON-nyelvtanú Ollama-választ kap. Az 8B meglévő
                # szöveges útvonalát és hívási interfészét nem módosítjuk.
                attempt_limit = min(limit + 170 * attempt, 1800) if structured_4b else limit
                if json_section is not None:
                    iterator = qwen_stream(prompt, load_prompt('system_4b.txt'), num_predict=attempt_limit,
                                           output_format='json')
                elif structured_4b:
                    iterator = qwen_stream(prompt, load_prompt('system_8b.txt'), num_predict=attempt_limit,
                                           strict_length=True)
                else:
                    iterator = qwen_stream(prompt, load_prompt('system_8b.txt'), num_predict=attempt_limit)
                for delta in iterator:
                    pieces.append(delta)
                    if on_token:
                        on_token(delta)
                    now = time.monotonic()
                    if now - previous_flush >= 0.25:
                        preview = render_current()
                        # A nyers, részben elkészült JSON nem jelenhet meg az
                        # összesítőben; csak a teljes, validált szakaszokat mutatjuk.
                        # A résztvevőmező nyers tokenjei sosem kerülnek az előnézetbe.
                        safe_preview = structured_4b or step_id == 'section-1'
                        _atomic_text(partial_file, preview if safe_preview
                                     else preview + '\n' + ''.join(pieces))
                        previous_flush = now
                output = ''.join(pieces).strip()
                if not output:
                    raise RuntimeError(f'A Qwen nem adott szöveget: {step_id}')
                if json_section is not None:
                    # A parser a JSON lezártságát, mezőit és adattípusait
                    # ellenőrzi. Csonka JSON nem menthető checkpointnak.
                    output = json.dumps(structured.parse_section(json_section, output),
                                        ensure_ascii=False, separators=(',', ':'))
                save_step(step_id, output)
                _atomic_text(partial_file, render_current())
                notify(label + ' elkészült', completed_count())
                return output
            except (RuntimeError, TimeoutError, ConnectionError, OSError, ValueError) as exc:
                msg = str(exc).lower()
                transient = isinstance(exc, (TimeoutError, ConnectionError, OSError, ValueError)) or any(
                    mark in msg for mark in ('timed out', 'timeout', 'időtúllép', 'stream hiba',
                                              'megszakadt', 'csonka szöveg', 'connection reset', '503', '502'))
                if not transient or attempt >= retries:
                    raise
                # A félbehagyott tokenek nem számítanak sikeres lépésnek;
                # a fájl előnézetét tisztítjuk, a kész checkpointot megőrizzük.
                _atomic_text(partial_file, render_current())
                notify(f'{label}: átmeneti Ollama-hiba; újrapróbálás {attempt+1}/{retries}', completed_count())
                time.sleep(min(2 ** attempt, 4))

    notify('Összesítés indítása / korábbi eredmények visszaolvasása', completed_count())
    # Az előző, esetleg félbeszakadt tokeneket nem adjuk hozzá az új válaszhoz.
    _atomic_text(partial_file, render_current())
    if use_notes:
        notes = []
        for i, part in enumerate(raw_parts):
            prompt = render_prompt('note.txt', INDEX=i+1, TOTAL=len(raw_parts), FACTS=part)
            notes.append(f'RÉSZ {i+1}:\n' + generate_one(f'note-{i}', prompt, min(200, configured_limit),
                         f'Átiratrész {i+1}/{note_count} tényeinek mentése'))
        # A hosszú hangfelvételeknél a jegyzetlistát hierarchikusan tömörítjük;
        # minden összefésült csoport önálló, visszaállítható ellenőrzőpont.
        for level, group_count in enumerate(compact_levels):
            merged = []
            for index in range(group_count):
                batch = notes[index*COMPACT_GROUP_SIZE:(index+1)*COMPACT_GROUP_SIZE]
                prompt = render_prompt('compact.txt', FACTS='\n\n'.join(batch))
                merged.append(f'CSOPORT {index+1}:\n' + generate_one(
                    f'compact-{level}-{index}', prompt, max(200, configured_limit),
                    f'Részjegyzet-egyesítés {level+1}. szint {index+1}/{group_count}'))
            notes = merged
        facts = '\n\n'.join(notes)
    else:
        facts = transcript.strip()
    # A témák és a feladatlista több apró JSON-ból épül fel. Egyetlen rész
    # legfeljebb 5-6 elemet kaphat, a teljes listát a szerver egyesíti.
    section_facts = {}
    for ix in section_piece_map:
        section_facts[ix] = _split_transcript(facts, planned_part_size) if len(facts) > planned_part_size else [facts]
    extra_steps = sum(len(parts) for parts in section_facts.values()) - len(section_facts)
    steps_total += extra_steps
    for index, (heading, instruction_file) in enumerate(SECTIONS):
        instruction = load_prompt(instruction_file)
        # A megőrzött tényjegyzetekből csak EGY rövid szakaszt ír a Qwen.
        # Így nincs egyetlen, órákig futó végső generálási művelet.
        if structured_4b:
            parts = section_facts.get(index)
            if parts and len(parts) > 1:
                if f'section-{index}' in checkpoint['steps']:
                    notify(f'{heading} (korábbi mentés)', completed_count())
                    continue
                item_results = []
                for j, part in enumerate(parts):
                    prompt = structured.make_prompt(index, instruction, part, title, started_at)
                    item_results.append(generate_one(
                        f'section-{index}-piece-{j}', prompt, json_limit,
                        f'{heading} {j+1}/{len(parts)}', json_section=index))
                # Nem kérünk újabb generálást az összeillesztéshez, mert az
                # megint elérné a tokenkorlátot. A szerver garantáltan lezárja.
                joined = structured.merge_sections(index, item_results)
                save_step(f'section-{index}', joined)
                _atomic_text(partial_file, render_current())
            else:
                prompt = structured.make_prompt(index, instruction, facts, title, started_at)
                limit = max(json_limit, 1050) if index == 4 else json_limit
                generate_one(f'section-{index}', prompt, limit,
                             f'{heading} ({index+1}/{len(SECTIONS)})', json_section=index)
        else:
            prompt = render_prompt('section_8b.txt', TITLE=title, STARTED_AT=started_at,
                                   HEADING=heading, INSTRUCTION=instruction, FACTS=facts)
            generate_one(f'section-{index}', prompt, configured_limit,
                         f'{heading} ({index+1}/{len(SECTIONS)})')

    result = render_current()
    _atomic_text(folder / FINAL_NAME, result)
    partial_file.unlink(missing_ok=True)
    notify('Az összesítő sikeresen elkészült', steps_total)
    return result
