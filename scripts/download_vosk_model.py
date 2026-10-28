"""Download the small Indian-English Vosk speech model (about 40 MB) into models/.

    python scripts/download_vosk_model.py
Needs internet once. The robot then recognises speech offline.
"""
from __future__ import annotations

import sys
import urllib.request
import zipfile
from pathlib import Path

NAME = "vosk-model-small-en-in-0.4"
URL = f"https://alphacephei.com/vosk/models/{NAME}.zip"
ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    dest = ROOT / "models"
    target = dest / NAME
    if target.is_dir():
        print(f"Already there: {target}")
        return 0
    dest.mkdir(exist_ok=True)
    zpath = dest / f"{NAME}.zip"
    print(f"Downloading {URL} ...")
    try:
        urllib.request.urlretrieve(URL, zpath)
        with zipfile.ZipFile(zpath) as z:
            z.extractall(dest)
    except Exception as exc:                       # network, disk, or a damaged download
        print(f"Failed: {exc}")
        return 1
    finally:
        zpath.unlink(missing_ok=True)
    print(f"Ready: {target}")
    return 0 if target.is_dir() else 1


if __name__ == "__main__":
    sys.exit(main())
