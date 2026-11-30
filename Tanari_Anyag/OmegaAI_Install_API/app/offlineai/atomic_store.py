"""Windows-safe atomic writes with per-write temp name and bounded retry."""
from __future__ import annotations
import os
import time
import uuid
from pathlib import Path


def atomic_text(path: Path, content: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with tmp.open('w', encoding='utf-8', newline='\n') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        for i in range(12):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if i == 11:
                    raise
                time.sleep(min(.08 * (i+1), .5))
    finally:
        tmp.unlink(missing_ok=True)
