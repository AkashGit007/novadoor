"""Create the two secrets the backend needs and save them in .env (never prints them, never overwrites good ones).

    python scripts/make_secrets.py

JWT_SECRET       signs login tokens.
SERVICE_API_KEY  what the camera worker sends to prove it is allowed to post events.
FACE_DATA_KEY    encrypts the face templates on disk (AES-GCM). LOSE IT AND EVERYONE MUST BE ENROLLED AGAIN: keep a copy safely.
Keep .env out of git and don't share it.
"""
from __future__ import annotations

import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vision.recognition.crypto import generate_key  # noqa: E402

MIN_LEN = 32


def set_key(lines: list[str], key: str, value: str) -> tuple[list[str], bool]:
    """Set KEY=value unless it already has a strong value. Returns (lines, changed)."""
    for i, line in enumerate(lines):
        name, sep, current = line.partition("=")
        if sep and name.strip() == key and not line.lstrip().startswith("#"):
            if len(current.strip()) >= MIN_LEN:
                return lines, False
            lines[i] = f"{key}={value}"
            return lines, True
    lines.append(f"{key}={value}")
    return lines, True


def main() -> int:
    env = ROOT / ".env"
    example = ROOT / ".env.example"
    if not env.exists():
        env.write_text(example.read_text(encoding="utf-8") if example.exists() else "", encoding="utf-8")
        print("Created .env")
    lines = env.read_text(encoding="utf-8").splitlines()
    changed = []
    for key in ("JWT_SECRET", "SERVICE_API_KEY"):
        lines, did = set_key(lines, key, secrets.token_urlsafe(48))
        if did:
            changed.append(key)
    lines, did = set_key(lines, "FACE_DATA_KEY", generate_key())
    if did:
        changed.append("FACE_DATA_KEY")
        print("IMPORTANT: copy the FACE_DATA_KEY line of .env to a safe place (password manager). Without it the enrolled faces cannot be read.")
    if not any(l.split("=", 1)[0].strip() == "BACKEND_URL" for l in lines):
        lines.append("BACKEND_URL=http://127.0.0.1:8000")      # where scripts/run_door.py sends events
        changed.append("BACKEND_URL")
    env.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Generated: {', '.join(changed)}" if changed else "All secrets already exist in .env; nothing changed.")
    print("Secrets are stored in .env (not shown here). Never commit or share that file.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
