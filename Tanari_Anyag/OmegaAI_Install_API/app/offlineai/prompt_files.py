"""UTF-8 szöveges prompt-sablonok. Az új összesítések fájlból olvasnak."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from .core import ROOT

_SOURCE_DIR = Path(__file__).resolve().parents[2] / 'prompts'
_NAME = re.compile(r'^[a-z0-9_]+\.txt$')
_TOKEN = re.compile(r'\{\{([A-Z][A-Z0-9_]*)\}\}')


def prompt_path(name: str) -> Path:
    if not _NAME.fullmatch(name):
        raise ValueError('Érvénytelen prompt-fájlnév.')
    # A futó OmegaAI gyökérkönyvtárának fájljai elsőbbséget élveznek.
    installed = ROOT / 'prompts' / name
    if installed.is_file():
        return installed
    bundled = _SOURCE_DIR / name
    if bundled.is_file():
        return bundled
    raise FileNotFoundError(f'Hiányzik a prompt: {installed}. Telepítsd a prompts mappát!')


def load_prompt(name: str) -> str:
    content = prompt_path(name).read_text(encoding='utf-8-sig').strip()
    if not content:
        raise ValueError(f'Üres prompt fájl: {name}')
    return content


def render_prompt(name: str, **values: object) -> str:
    """Csak a sablont helyettesíti: az átirat saját {{TOKEN}} szövege nem fut újra."""
    template = load_prompt(name)

    def replacement(match: re.Match) -> str:
        field = match.group(1)
        if field not in values:
            raise ValueError(f'Ismeretlen sablonváltozó: {field} ({name})')
        return str(values[field])

    return _TOKEN.sub(replacement, template)


def fingerprint() -> str:
    """Módosított promptnál a régi checkpoint nem keveredhet új eredménnyel."""
    names = [
        'system_8b.txt', 'system_4b.txt', 'note.txt', 'compact.txt',
        'section_8b.txt', 'section_4b.txt', 'direct_note.txt',
        'direct_summary.txt', 'direct_format.txt',
    ]
    names += [f'instruction_{i:02d}.txt' for i in range(1, 9)]
    names += [f'json_extra_{i:02d}.txt' for i in range(1, 9)]
    digest = hashlib.sha256()
    for name in names:
        digest.update(name.encode('utf-8') + b'\0')
        digest.update(load_prompt(name).encode('utf-8') + b'\0')
    return digest.hexdigest()
