"""Phase 2 demo: camera -> detection (every N frames) -> tracking (every frame) -> overlay.

Usage (from project root):
    python scripts/run_tracking.py
    python scripts/run_tracking.py --type file --source data/clip.mp4
    python scripts/run_tracking.py --headless --max-frames 200
"""
from __future__ import annotations

import argparse
import logging
import os
import time
from collections import deque

import cv2

from vision.camera import FrameGrabber, create_camera
from vision.config import load_config
from vision.detection import create_detector
from vision.logging_setup import configure_logging
from vision.pipeline.metrics import RateMeter
from vision.pipeline.overlay import draw_hud, draw_tracks
from vision.tracking import create_tracker

logger = logging.getLogger("run_tracking")
TRAIL_LENGTH = 40


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 2: tracking demo")
    parser.add_argument("--config", default=None)
    parser.add_argument("--source", default=None)
    parser.add_argument("--type", default=None, choices=["webcam", "rtsp", "file"])
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--max-frames", type=int, default=0)
    args = parser.parse_args()

    configure_logging(os.getenv("LOG_LEVEL", "INFO"))
    cfg = load_config(args.config)
    if args.source is not None:
        cfg.camera.source = int(args.source) if args.source.isdigit() else args.source
    if args.type:
        cfg.camera.type = args.type

    detector = create_detector(cfg.detection)
    detector.load()
    tracker = create_tracker(cfg.tracking)
    camera = create_camera(cfg.camera)
    grabber = FrameGrabber(
        camera,
        reconnect_delay_s=cfg.camera.reconnect_delay_s,
        max_reconnect_attempts=cfg.camera.max_reconnect_attempts,
        lossless=cfg.camera.type == "file",
    )
    grabber.start()

    fps = RateMeter()
    trails: dict[int, deque] = {}
    seen_ids: set[int] = set()
    infer_ms, processed = 0.0, 0
    tracks: list = []
    try:
        while True:
            frame = grabber.get(timeout=1.0)
            if frame is None:
                if grabber.finished:
                    logger.info("Source finished")
                    break
                continue

            if frame.index % cfg.detection.every_n_frames == 0:
                t0 = time.perf_counter()
                detections = detector.detect(frame.image)
                infer_ms = (time.perf_counter() - t0) * 1000
                tracks = tracker.update(detections)
            else:
                tracks = tracker.predict()   # cheap: extrapolate boxes between detections

            for t in tracks:
                if t.track_id not in seen_ids:
                    seen_ids.add(t.track_id)
                    logger.info("TRACK_STARTED id=%d", t.track_id)
                trails.setdefault(t.track_id, deque(maxlen=TRAIL_LENGTH)).append(
                    tuple(round(v) for v in t.box.foot_point))
            for gone in set(trails) - {t.track_id for t in tracks}:
                del trails[gone]   # drop trails of tracks that are no longer shown

            processed += 1
            fps.tick()
            if processed % 30 == 0:
                logger.info("frames=%d fps=%.1f infer=%.0fms active_tracks=%d unique_ids=%d",
                            processed, fps.rate, infer_ms, len(tracks), len(seen_ids))

            if not args.headless:
                view = frame.image.copy()
                draw_tracks(view, tracks, trails)
                draw_hud(view, [f"FPS {fps.rate:.1f}", f"Infer {infer_ms:.0f} ms",
                                f"Active tracks {len(tracks)}", f"Unique IDs seen {len(seen_ids)}",
                                "q = quit"])
                cv2.imshow("Phase 2 - Tracking", view)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
            if args.max_frames and processed >= args.max_frames:
                break
    except KeyboardInterrupt:
        pass
    finally:
        grabber.stop()
        cv2.destroyAllWindows()
    logger.info("Done. frames=%d avg_fps=%.1f unique_ids=%d", processed, fps.rate, len(seen_ids))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
