"""Follow a JSON-lines file as it grows (like `tail -f`), yielding each new line as a dict."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Callable, Iterator

logger = logging.getLogger(__name__)


def follow(path: str | Path, *, from_start: bool = False, poll_s: float = 0.3,
           stop: Callable[[], bool] = lambda: False, sleep: Callable[[float], None] = time.sleep) -> Iterator[dict]:
    """New complete lines only. Waits for the file to appear, survives truncation, skips damaged lines.

    By default old lines are NOT replayed (a restarted robot must not greet yesterday's arrivals).
    """
    p = Path(path)
    pos: int | None = 0 if from_start else None
    buf = b""
    while not stop():
        try:
            size = p.stat().st_size
        except OSError:
            sleep(poll_s)
            continue
        if pos is None:
            pos = size
        if size < pos:                         # file was emptied or replaced
            pos, buf = 0, b""
        if size > pos:
            with p.open("rb") as f:
                f.seek(pos)
                data = f.read(size - pos)
            pos += len(data)
            buf += data
            *lines, buf = buf.split(b"\n")     # last piece may be a half-written line: keep it for next time
            for line in lines:
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    logger.warning("Skipping a damaged line in %s", p)
                    continue
                if isinstance(obj, dict):
                    yield obj
            continue
        sleep(poll_s)
