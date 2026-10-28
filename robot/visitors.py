"""Local visitor log (JSON lines). Stores the typed-out words only: never audio, never the visitor's face."""
from __future__ import annotations

import json
import os
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .dialogue import VisitorRecord


class VisitorLog:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, rec: VisitorRecord) -> None:
        # 0o600: personal data, readable by the owner only (applies when the file is first created)
        fd = os.open(self._path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(rec), ensure_ascii=False) + "\n")

    def purge_older_than(self, cutoff: datetime) -> int:
        """Delete visitors recorded before `cutoff` (timezone-aware). Returns how many were removed.

        Lines that cannot be read or have no time zone are KEPT (never destroy what we cannot judge). The file is rewritten
        in one step; a visitor appended during that instant could be lost, so run it while nobody is at the door.
        """
        if not self._path.is_file():
            return 0
        kept, removed = [], 0
        for line in self._path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                when = datetime.fromisoformat(json.loads(line)["occurred_at"])
            except (ValueError, KeyError, TypeError):
                kept.append(line)
                continue
            if when.tzinfo is not None and when < cutoff:
                removed += 1
            else:
                kept.append(line)
        if removed:
            tmp = self._path.with_name(self._path.name + ".tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write("".join(k + "\n" for k in kept))
            os.replace(tmp, self._path)
        return removed
