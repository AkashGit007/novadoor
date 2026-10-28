"""Record a short test clip so door logic can be replayed identically (and tuned) without walking again.

    python scripts/record_clip.py --seconds 30 --out data/door_test.mp4
    python scripts/run_door.py --type file --source data/door_test.mp4

The clip contains faces: keep it local and delete it when you are done.
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2

from vision.camera import FrameGrabber, create_camera
from vision.config import load_config


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None)
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--out", default="data/door_test.mp4")
    ap.add_argument("--fps", type=float, default=15, help="playback fps of the saved clip")
    args = ap.parse_args()
    cfg = load_config(args.config)
    grabber = FrameGrabber(create_camera(cfg.camera), reconnect_delay_s=cfg.camera.reconnect_delay_s,
                           max_reconnect_attempts=cfg.camera.max_reconnect_attempts)
    grabber.start()
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    writer, n, interval, last = None, 0, 1.0 / args.fps, 0.0
    end = time.monotonic() + args.seconds
    try:
        while time.monotonic() < end:
            f = grabber.get(timeout=1.0)
            if f is None:
                continue
            now = time.monotonic()
            if now - last < interval:
                continue
            last = now
            if writer is None:
                h, w = f.image.shape[:2]
                writer = cv2.VideoWriter(args.out, cv2.VideoWriter_fourcc(*"mp4v"), args.fps, (w, h))
            writer.write(f.image)
            n += 1
            view = f.image.copy()
            cv2.putText(view, f"REC {end - now:4.0f}s  (q = stop)", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                        (0, 0, 255), 2)
            cv2.imshow("Recording", view)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        if writer:
            writer.release()
        grabber.stop()
        cv2.destroyAllWindows()
    print(f"Saved {n} frames to {args.out}")
    return 0 if n else 1


if __name__ == "__main__":
    raise SystemExit(main())
