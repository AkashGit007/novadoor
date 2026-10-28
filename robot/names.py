"""How to address a person: spoken-name override > meta.json 'spoken_name' > meta.json 'name'."""
from __future__ import annotations

import json
import re
from pathlib import Path

_SAFE_CODE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


class NameBook:
    def __init__(self, enrollment_dir: str | Path, spoken_names: dict[str, str] | None = None) -> None:
        self._root = Path(enrollment_dir)
        self._spoken = dict(spoken_names or {})

    def name_for(self, code: str | None) -> str | None:
        """Read fresh each time, so a renamed or newly enrolled person is picked up without a restart."""
        if not code or not _SAFE_CODE.match(code):
            return None
        if self._spoken.get(code):
            return self._spoken[code]
        meta = self._root / code / "meta.json"
        try:
            data = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        name = (data.get("spoken_name") or data.get("name") or "").strip()
        return name if name and name != code else None
