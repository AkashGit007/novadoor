"""Download a Piper natural voice (about 60 MB) into models/piper/.

    python scripts/download_piper_voice.py
    python scripts/download_piper_voice.py --voice en_US-lessac-medium

Needs internet once. Then in config/robot.yaml:
    speaker:
      engine: piper
      piper_model: models/piper/en_GB-alan-medium.onnx
Voices: https://rhasspy.github.io/piper-samples/ (the name looks like en_GB-alan-medium).
"""
from __future__ import annotations

import argparse
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"
VOICE_RE = re.compile(r"^([a-z]{2})_([A-Z]{2})-([A-Za-z0-9_]+)-([a-z_]+)$")     # en_GB-alan-medium


def voice_urls(voice: str) -> list[str]:
    """en_GB-alan-medium -> the .onnx model and its .onnx.json settings file."""
    m = VOICE_RE.match(voice)
    if not m:
        raise ValueError(f"Voice name '{voice}' should look like en_GB-alan-medium")
    lang, region, name, quality = m.groups()
    stem = f"{BASE}/{lang}/{lang}_{region}/{name}/{quality}/{voice}"
    return [f"{stem}.onnx", f"{stem}.onnx.json"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--voice", default="en_GB-alan-medium")
    args = ap.parse_args(argv)
    try:
        urls = voice_urls(args.voice)
    except ValueError as exc:
        print(exc)
        return 2
    dest = ROOT / "models" / "piper"
    dest.mkdir(parents=True, exist_ok=True)
    for url in urls:
        target = dest / url.rsplit("/", 1)[1]
        if target.is_file() and target.stat().st_size > 0:
            print(f"Already there: {target}")
            continue
        part = target.with_name(target.name + ".part")
        print(f"Downloading {url} ...")
        try:
            urllib.request.urlretrieve(url, part)
            part.replace(target)                       # only a complete download gets the real name
        except Exception as exc:                        # network, disk
            part.unlink(missing_ok=True)
            print(f"Failed: {exc}")
            return 1
    print(f"Ready: {dest / (args.voice + '.onnx')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
