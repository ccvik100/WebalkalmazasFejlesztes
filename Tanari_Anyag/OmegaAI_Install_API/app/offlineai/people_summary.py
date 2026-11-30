"""Biztonságos résztvevőlista az eredeti átirat alapján (LLM-től független)."""
from __future__ import annotations

import re
from collections.abc import Iterable

SPEAKER = re.compile(r'(?i)\bSPEAKER[_-]?(\d{1,4})\b')
# Tudatosan konzervatív: egy név 2-4 tulajdonnévi szó, nem mondat.
WORD = r'[A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]+(?:[-][A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]+)?'
PERSON = re.compile(rf'(?:[Dd]r\.\s+)?{WORD}(?:\s+{WORD}){{1,3}}')
HEADER = re.compile(r'^\s*(?:\[[^\]\n]{1,65}\]\s*)?([^:\n]{1,90}):\s*\S+')
PREFIX = re.compile(r'(?i)^(?:(?:név szerint )?említett személyek|résztvevők|felszólalók|személyek)\s*:\s*')


def _speaker_id(value: str) -> str | None:
    match = SPEAKER.fullmatch(value.strip())
    return 'SPEAKER_' + match.group(1) if match else None


def _name(value: str) -> str | None:
    value = re.sub(r'\s*\([^()]{1,60}\)\s*$', '', value.strip())
    value = value.strip().strip('\u201e\u201d"\'`*_ .')
    return value if len(value) <= 75 and PERSON.fullmatch(value) else None


def transcript_speakers(transcript: str) -> list[str]:
    found = []
    for line in transcript.splitlines():
        match = HEADER.match(line)
        if not match:
            continue
        label = match.group(1).strip()
        valid = _speaker_id(label) or _name(label)
        if valid and valid.casefold() not in {s.casefold() for s in found}:
            found.append(valid)
    # Néhány régi átirat a következő SPEAKER címkét is ugyanarra a sorra írta.
    for match in re.finditer(r'(?i)(?<!\w)(SPEAKER[_-]?\d{1,4})\s*:\s*\S+', transcript):
        value = _speaker_id(match.group(1))
        if value and value.casefold() not in {s.casefold() for s in found}:
            found.append(value)
    return found


def _from_model(raw: str | Iterable[str]) -> list[str]:
    if isinstance(raw, str):
        lines = raw.splitlines()
    else:
        lines = [item for item in raw if isinstance(item, str)]
    candidates = []
    for line in lines:
        # A beszélő címkéjét akkor is észrevesszük, ha a Qwen utána mondatot másolt.
        candidates.extend('SPEAKER_' + match.group(1) for match in SPEAKER.finditer(line))
        plain = re.sub(r'^\s*(?:[-*•]|\d+[.)])\s*', '', line.strip())
        plain = PREFIX.sub('', plain)
        for item in re.split(r'[,;•]', plain):
            candidate = _name(item)
            if candidate:
                candidates.append(candidate)
    return candidates


def people_only(transcript: str, model_people: str | Iterable[str]) -> list[str]:
    """Csak igazolt név vagy eredeti felszólaló, stabil és duplikátummentes."""
    speakers = transcript_speakers(transcript)
    documented_ids = {s.casefold() for s in speakers if _speaker_id(s)}
    # Nem számít érvényes névnek egy Qwen által kitalált, az átiratból hiányzó név.
    source = transcript.casefold()
    result = list(speakers)
    seen = {s.casefold() for s in result}
    for candidate in _from_model(model_people):
        person_id = _speaker_id(candidate)
        if person_id:
            if person_id.casefold() not in documented_ids:
                continue
            candidate = person_id
        else:
            name = _name(candidate)
            if not name:
                continue
            # Szóhatárok: a modell ne használhasson részszavakat névként.
            if not re.search(r'(?<!\w)' + re.escape(name.casefold()) + r'(?!\w)', source):
                continue
            candidate = name
        if candidate.casefold() not in seen:
            seen.add(candidate.casefold())
            result.append(candidate)
    return result


def sanitize_direct_summary(text: str, transcript: str) -> str:
    """A szabad szöveges API kimenet személyfejezetét is szűrjük."""
    head = re.search(r'(?im)^([ \t]*#{0,3}[ \t]*RÉSZTVEVŐK\s*/\s*EMLÍTETT SZEMÉLYEK[ \t]*)$', text)
    if not head:
        return text
    next_head = re.search(r'(?im)^[ \t]*#{0,3}[ \t]*FŐ TÉMÁK[ \t]*$', text[head.end():])
    if not next_head:
        return text
    end = head.end() + next_head.start()
    replacement = '\n\n' + ('\n'.join('- ' + name for name in people_only(transcript, text[head.end():end])) or 'Nincs egyértelműen rögzített információ.') + '\n\n'
    return text[:head.end()] + replacement + text[end:]


class PeopleStreamFilter:
    """Az SSE-ben sem látszhat a beszélőfejezet nyers, mondatos szövege.

    A többi fejezetet soronként, a FŐ TÉMÁK után ismét tokenenként továbbítja.
    """

    def __init__(self, transcript: str, on_token):
        self.transcript = transcript
        self.send = on_token
        self.state = 'before'
        self.buffer = ''

    def feed(self, delta: str) -> None:
        if self.state == 'after':
            self.send(delta)
            return
        self.buffer += delta
        if self.state == 'before':
            while '\n' in self.buffer:
                line, self.buffer = self.buffer.split('\n', 1)
                label = line.strip().strip('#').strip()
                self.send(line + '\n')
                if label.casefold() == 'résztvevők / említett személyek':
                    self.state = 'people'
                    break
        if self.state == 'people':
            match = re.search(r'(?im)^\s*#{0,3}\s*FŐ TÉMÁK[ \t]*(?:\r?\n|$)', self.buffer)
            if match:
                names = people_only(self.transcript, self.buffer[:match.start()])
                cleaned = '\n'.join('- ' + value for value in names)
                self.send('\n' + (cleaned or 'Nincs egyértelműen rögzített információ.') + '\n\n')
                self.send(self.buffer[match.start():])
                self.buffer = ''
                self.state = 'after'

    def finish(self) -> None:
        if self.state == 'people':
            names = people_only(self.transcript, self.buffer)
            self.send('\n' + ('\n'.join('- ' + value for value in names) or
                                 'Nincs egyértelműen rögzített információ.') + '\n')
        elif self.buffer:
            self.send(self.buffer)
        self.buffer = ''
