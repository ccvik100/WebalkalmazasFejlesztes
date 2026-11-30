"""Qwen 4B: rövid, strukturált JSON szakaszok -> determinisztikus Markdown.

A forrás a kész átirat. A JSON nem kerül közvetlenül a summary.txt-be;
a HTML, a .NET átjáró és a TXT/Markdown export ugyanazt az UTF-8
Markdown szöveget kapja. A 8B meglévő útvonala változatlan.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Mapping

from .prompt_files import load_prompt, render_prompt
from .people_summary import people_only

FORMAT_ID = '4b-structured-markdown-v2-chunked'
NO_DATA = 'Nincs egyértelműen rögzített információ.'
UNKNOWN = 'Nincs megadva'
SECTION_KEYS = (
    'summary', 'mentioned', 'topics', 'decisions', 'tasks',
    'questions', 'risks', 'next_steps',
)

EXAMPLES = (
    '{"summary":"3-6 teljes, összefüggő, tényszerű magyar mondat."}',
    '{"mentioned":["Az átiratban név szerint szereplő, nem felszólaló személy"]}',
    '{"topics":["Rövid, önálló napirend vagy téma"]}',
    '{"decisions":[{"decision":"Konkrét, egyértelműen meghozott döntés",'
    '"result":"elfogadva"}]}',
    '{"tasks":[{"task":"Konkrét teendő", "owner":null,'
    '"deadline":null,"priority":null}]}',
    '{"questions":["Ténylegesen megválaszolatlan kérdés"]}',
    '{"risks":["A megbeszélésen elhangzott konkrét kockázat"]}',
    '{"next_steps":["Az elhangzott következő teendő"]}',
)

def make_prompt(index: int, instruction: str, facts: str, title: str, started_at: str) -> str:
    return render_prompt('section_4b.txt', TITLE=title, STARTED_AT=started_at,
                         INSTRUCTION=instruction,
                         EXTRA=load_prompt(f'json_extra_{index + 1:02d}.txt'),
                         JSON_EXAMPLE=EXAMPLES[index], FACTS=facts)


def _parse_object(raw: str) -> dict:
    cleaned = raw.strip().lstrip('\ufeff')
    if cleaned.startswith('```'):
        cleaned = re.sub(r'^```(?:json)?\s*', '', cleaned, flags=re.I)
        cleaned = re.sub(r'\s*```$', '', cleaned)
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError('A Qwen JSON-válasza hiányos vagy hibás (nem mentjük ellenőrzőpontnak).') from exc
    if not isinstance(value, dict):
        raise ValueError('A Qwen válaszának JSON objektumnak kell lennie.')
    return value


def parse_section(index: int, raw: str) -> dict:
    """Strukturált rész ellenőrzése. Csonka JSON nem lehet sikeres checkpoint."""
    value = _parse_object(raw)
    key = SECTION_KEYS[index]
    if key not in value:
        raise ValueError(f'Hiányzó JSON mező: {key}')
    data = value[key]
    if key == 'summary':
        if not isinstance(data, str):
            raise ValueError('A summary mezőnek szövegnek kell lennie.')
        return {key: data.strip()[:2000]}
    if not isinstance(data, list):
        raise ValueError(f'A {key} mezőnek listának kell lennie.')
    parsed = []
    for item in data[:40]:
        if key in {'decisions', 'tasks'}:
            if not isinstance(item, dict):
                raise ValueError(f'A {key} listában objektumok kellenek.')
            if key == 'decisions':
                if not isinstance(item.get('decision'), str):
                    raise ValueError('Hiányzó döntésszöveg.')
                parsed.append({'decision': item['decision'].strip()[:450],
                               'result': str(item.get('result') or '').strip()[:100]})
            else:
                if not isinstance(item.get('task'), str):
                    raise ValueError('Hiányzó feladatszöveg.')
                parsed.append({'task': item['task'].strip()[:450],
                               'owner': str(item.get('owner') or '').strip()[:140],
                               'deadline': str(item.get('deadline') or '').strip()[:100],
                               'priority': str(item.get('priority') or '').strip()[:80]})
        elif isinstance(item, str):
            parsed.append(item.strip()[:450])
        else:
            raise ValueError(f'A {key} elemei szövegek legyenek.')
    return {key: parsed}


def _plain(value: object) -> str:
    # Soronként és cellánként neutralizált tartalom; a formázó strukturálja a szöveget.
    cleaned = re.sub(r'\s+', ' ', str(value or '')).strip()
    return cleaned.replace('\\', '\\\\').replace('|', '\\|')


def _unique(items: list[str]) -> list[str]:
    seen = set()
    result = []
    for s in items:
        plain = _plain(s)
        signature = re.sub(r'\W+', '', plain.casefold())
        if plain and signature and signature not in seen:
            result.append(plain)
            seen.add(signature)
    return result


def _bullets(items: list[str]) -> str:
    rows = _unique(items)
    return '\n'.join('- ' + item for item in rows) if rows else NO_DATA



def render_markdown(title: str, started_at: str, transcript: str,
                    section_answers: Mapping[str, str], headings: list[str]) -> str:
    """A modell 4B-s JSON-jából egységes Markdown táblázatok/címsorok."""
    normalized = {}
    for i, heading in enumerate(headings):
        if heading in section_answers:
            normalized[heading] = parse_section(i, section_answers[heading])[SECTION_KEYS[i]]
    output = ['# MEGBESZÉLÉS ÖSSZEFOGLALÓ', '',
              '**' + _plain(title or 'Megbeszélés') + '**',
              '**Időpont:** ' + magyar_datum(started_at), '']
    for i, heading in enumerate(headings):
        key = SECTION_KEYS[i]
        data = normalized.get(heading)
        output.extend(['## ' + heading, ''])
        if key == 'summary':
            output.append(_plain(data) if data else NO_DATA)
        elif key == 'mentioned':
            # Soha nem jelenítünk meg mondatokat: csak valós név vagy SPEAKER_XX.
            names = people_only(transcript, data or [])
            output.append(_bullets(names))
        elif key == 'tasks':
            distinct = set()
            for item in data or []:
                task = _plain(item['task'])
                fingerprint = re.sub(r'\W+', '', task.casefold())
                if not task or fingerprint in distinct:
                    continue
                distinct.add(fingerprint)
                output.extend([
                    f'- [ ] **{len(distinct)}. {task}**',
                    '  - Felelős: ' + (_plain(item['owner']) or UNKNOWN),
                    '  - Határidő: ' + (_plain(item['deadline']) or UNKNOWN),
                    '  - Prioritás: ' + (_plain(item['priority']) or UNKNOWN),
                    ''
                ])
            if not distinct:
                output.append(NO_DATA)
        elif key == 'decisions':
            output.extend(['| Döntés | Eredmény |', '|---|---|'])
            distinct = set()
            for item in data or []:
                decision = _plain(item['decision'])
                signature = re.sub(r'\W+', '', decision.casefold())
                if not decision or signature in distinct:
                    continue
                distinct.add(signature)
                status = _plain(item['result']).casefold()
                # Soha ne legyen egy 4B által kitalált külön "elfogadva" alapértelmezés.
                result = {'elfogadva':'Elfogadva', 'elutasítva':'Elutasítva'}.get(status, 'Ellenőrizendő')
                output.append(f'| {decision} | {result} |')
            if not distinct:
                output.append('| ' + NO_DATA + ' | – |')
        else:
            output.append(_bullets(data or []))
        output.append('')
    output.extend(['---', '', '*Automatikusan készített összesítő; a döntéseket, neveket és felelősöket '
                   'az eredeti átirat alapján ellenőrizni kell.*', ''])
    return '\n'.join(output)


def magyar_datum(raw: str) -> str:
    value = str(raw or '').strip()
    try:
        # Beállítás szerint a megbeszélés HELYI idejét írjuk ki, nem alakítunk át UTC-ra.
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return parsed.strftime('%Y.%m.%d %H:%M')
    except (ValueError, TypeError):
        return _plain(value) or UNKNOWN


def merge_sections(index: int, chunks: list[str]) -> str:
    """Model output merge on server, not another token-bound model generation."""
    key = SECTION_KEYS[index]
    seen = set()
    merged = []
    for raw in chunks:
        values = parse_section(index, raw)[key]
        for item in values:
            signature = re.sub(r'\W+', '', str(item.get('decision') or item.get('task') or '') if isinstance(item,dict) else str(item)).casefold()
            if signature and signature not in seen:
                seen.add(signature)
                merged.append(item)
    return json.dumps({key:merged}, ensure_ascii=False, separators=(',',':'))
