"""Take a test picture or record a clip from the camera WITHOUT a screen (works over SSH on the Pi).

    python scripts/pi_capture.py --snapshot data/door_snapshot.jpg
    python scripts/pi_capture.py --clip 45 --out data/door_test.mp4
    python scripts/pi_capture.py --clip 20 --out data/person_E001.mp4 --source 0

The camera comes from config/camera_config.yaml (camera.type / camera.source); --type / --source override it.
Snapshot: prints the picture size and says whether the light is usable (exit code 0 = usable, 2 = fix the scene).
Clip: written at the speed the camera really delivers, so it plays back in real time.
The pictures and clips contain faces: keep them on the Pi and delete them when you are done.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402

from vision.camera import FrameGrabber, create_camera  # noqa: E402
from vision.config import load_config  # noqa: E402
from vision.pipeline.capture import assess_frame, choose_clip_fps  # noqa: E402

WARMUP_FRAMES = 15          # cameras need a moment for auto exposure / white balance
FIRST_FRAME_TIMEOUT_S = 20.0
RATE_PROBE_S = 1.5          # frames are held this long to measure the real camera speed before writing
NO_CAMERA_HELP = (
    "No picture received from the camera.\n"
    "  USB webcam : run  v4l2-ctl --list-devices  and set camera.source to the first /dev/videoN number\n"
    "  RTSP camera: check the URL, user, password, and that the Pi can reach the camera's address\n"
    "  Also make sure no other program is using the camera. Stop the door service first:\n"
    "       sudo systemctl stop novadoor-door"
)


def _start(args) -> FrameGrabber:
    cfg = load_config(args.config)
    if args.source is not None:
        cfg.camera.source = int(args.source) if args.source.isdigit() else args.source
    if args.type:
        cfg.camera.type = args.type
    # a tool run by hand should give up (and say why) instead of retrying forever
    attempts = cfg.camera.max_reconnect_attempts or 3
    grabber = FrameGrabber(create_camera(cfg.camera), reconnect_delay_s=cfg.camera.reconnect_delay_s,
                           max_reconnect_attempts=attempts, lossless=cfg.camera.type == "file")
    grabber.start()
    return grabber


def _next_frame(grabber: FrameGrabber, timeout_s: float):
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        f = grabber.get(timeout=0.5)
        if f is not None:
            return f
        if grabber.finished:
            return None
    return None


def snapshot(args) -> int:
    grabber = _start(args)
    try:
        frame = _next_frame(grabber, FIRST_FRAME_TIMEOUT_S)
        if frame is None:
            print(NO_CAMERA_HELP)
            return 1
        for _ in range(WARMUP_FRAMES):           # let exposure settle, keep the newest picture
            nxt = _next_frame(grabber, 2.0)
            if nxt is None:
                break
            frame = nxt
    finally:
        grabber.stop()
    out = Path(args.snapshot)
    out.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(out), frame.image):
        print(f"Could not write {out}")
        return 1
    r = assess_frame(frame.image)
    print(f"Saved {out}  ({r.width}x{r.height})")
    print(f"brightness {r.brightness:.0f} (ok 50-215)   contrast {r.contrast:.0f}   sharpness {r.sharpness:.0f}"
          f"   very-bright {r.blown_fraction * 100:.0f}%   very-dark {r.black_fraction * 100:.0f}%")
    if r.usable:
        print("LIGHT OK: this picture is usable.")
        return 0
    print("PROBLEMS:")
    for p in r.problems:
        print(f"  - {p}")
    print("Fix the scene (light / camera position) and run this again.")
    return 2


def _open_writer(path: Path, frames: list, seconds: float, cap: float):
    fps = choose_clip_fps(len(frames), seconds, cap=cap)
    h, w = frames[0].shape[:2]
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    if not writer.isOpened():
        return None, fps
    for img in frames:
        writer.write(img)
    return writer, fps


def record(args) -> int:
    if args.clip <= 0:
        print("--clip must be more than 0 seconds")
        return 1
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    grabber = _start(args)
    writer, written, pending = None, 0, []
    try:
        first = _next_frame(grabber, FIRST_FRAME_TIMEOUT_S)
        if first is None:
            print(NO_CAMERA_HELP)
            return 1
        h, w = first.image.shape[:2]
        print(f"Recording {args.clip:.0f} s at {w}x{h}. People may now walk in view.")
        t0 = last_kept = last_report = time.monotonic()
        end = t0 + args.clip
        min_gap = 0.9 / args.fps                  # never store more than --fps frames per second
        pending.append(first.image)
        while time.monotonic() < end:
            f = _next_frame(grabber, 2.0)
            if f is None:
                if grabber.finished:
                    break
                continue
            now = time.monotonic()
            if now - last_kept < min_gap:
                continue
            last_kept = now
            if writer is None:
                pending.append(f.image)
                if now - t0 >= RATE_PROBE_S:
                    writer, fps = _open_writer(out, pending, now - t0, args.fps)
                    if writer is None:
                        print(f"Could not open {out} for writing")
                        return 1
                    written, pending = len(pending), []
                    print(f"Writing at {fps:.1f} frames per second")
            else:
                writer.write(f.image)
                written += 1
            if now - last_report >= 5:
                last_report = now
                print(f"  {max(0, end - now):3.0f} s left")
        if writer is None and pending:            # clip shorter than the probe time
            writer, _fps = _open_writer(out, pending, max(time.monotonic() - t0, 0.001), args.fps)
            written = len(pending) if writer is not None else 0
    finally:
        if writer is not None:
            writer.release()
        grabber.stop()
    if written == 0:
        print("No frames were recorded.")
        return 1
    print(f"Saved {written} frames to {out}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=None)
    ap.add_argument("--source", default=None, help="webcam number or RTSP URL (default: from config)")
    ap.add_argument("--type", default=None, choices=["webcam", "rtsp", "file"])
    ap.add_argument("--snapshot", metavar="FILE", help="save one picture and judge the light")
    ap.add_argument("--clip", type=float, metavar="SECONDS", help="record a clip of this length")
    ap.add_argument("--out", default="data/door_test.mp4", help="clip file (with --clip)")
    ap.add_argument("--fps", type=float, default=15.0, help="highest frame rate stored in a clip (default 15)")
    args = ap.parse_args()
    if bool(args.snapshot) == bool(args.clip):
        print("Choose exactly one:  --snapshot FILE   or   --clip SECONDS --out FILE")
        return 1
    return snapshot(args) if args.snapshot else record(args)


if __name__ == "__main__":
    raise SystemExit(main())
