"""Show what the face detector sees in a clip or photo. Use it when enrollment says "several faces" or "no face".

    python scripts/inspect_clip.py clips\\me.mp4                 # frame at 2 seconds
    python scripts/inspect_clip.py clips\\me.mp4 --at 10 --out data\\debug_frame.jpg
    python scripts/inspect_clip.py photos\\me1.jpg

Writes ONE annotated picture (default data/debug_frame.jpg) with a numbered box on every face found, and prints each
face's size, score and quality result. Open the picture, then delete it (it is a photo of a person).
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402

from vision.config import load_config  # noqa: E402
from vision.logging_setup import configure_logging  # noqa: E402
from vision.pipeline.recognition_setup import load_components  # noqa: E402
from vision.recognition.enrollment import downscale  # noqa: E402


def read_frame(path: Path, at_s: float):
    if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
        return cv2.imread(str(path), cv2.IMREAD_COLOR)
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return None
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, at_s * 1000.0)
        ok, frame = cap.read()
        return frame if ok else None
    finally:
        cap.release()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path")
    ap.add_argument("--at", type=float, default=2.0, help="video: second to look at")
    ap.add_argument("--out", default="data/debug_frame.jpg")
    ap.add_argument("--config", default=None)
    args = ap.parse_args()

    p = Path(args.path)
    if not p.is_file():
        print(f"File not found: {p}")
        return 1
    img = read_frame(p, args.at)
    if img is None:
        print("Could not read a picture from that file (try another --at, or convert the video to .mp4).")
        return 1
    img = downscale(img)
    configure_logging(os.getenv("LOG_LEVEL", "WARNING"))
    cfg = load_config(args.config)
    comps = load_components(cfg)
    faces = sorted(comps.detector.detect(img), key=lambda f: f.box.width * f.box.height, reverse=True)
    print(f"Picture size {img.shape[1]}x{img.shape[0]}; faces found: {len(faces)}")
    for i, f in enumerate(faces, 1):
        q = comps.quality.check(img, f)
        x1, y1, x2, y2 = f.box.as_int()
        color = (60, 200, 60) if q.ok else (0, 0, 230)
        cv2.rectangle(img, (x1, y1), (x2, y2), color, 2)
        cv2.putText(img, f"#{i} {f.score:.2f}", (x1, max(15, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
        verdict = "OK" if q.ok else "rejected: " + ", ".join(q.reasons)
        print(f"  #{i}: width {f.box.width:.0f}px, score {f.score:.2f}, area vs largest "
              f"{(f.box.width * f.box.height) / (faces[0].box.width * faces[0].box.height):.2f}x -> {verdict}")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), img)
    print(f"Saved {out}. Green = usable, red = rejected. Delete the picture when done.")
    if len(faces) > 1:
        print("Several faces: if #2 and later are small or are not real people, enrollment will now use #1 "
              "(dominant face). If they are similar in size to #1, re-record with only one person near the camera.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
