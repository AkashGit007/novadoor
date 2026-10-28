"""Phase 1 demo: camera -> person detection -> live overlay.

Usage (from project root):
    python scripts/run_detection.py
    python scripts/run_detection.py --source data/clip.mp4 --type file
    python scripts/run_detection.py --headless --max-frames 100
"""
from __future__ import annotations

import argparse
import logging
import os
import time

import cv2

from vision.camera import FrameGrabber, create_camera
from vision.config import load_config
from vision.detection import create_detector
from vision.logging_setup import configure_logging
from vision.pipeline.metrics import RateMeter
from vision.pipeline.overlay import draw_detections, draw_hud

logger = logging.getLogger("run_detection")


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 1: person detection demo")
    parser.add_argument("--config", default=None)
    parser.add_argument("--source", default=None, help="override camera source")
    parser.add_argument("--type", default=None, choices=["webcam", "rtsp", "file"])
    parser.add_argument("--headless", action="store_true", help="no window; print stats")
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
    camera = create_camera(cfg.camera)
    grabber = FrameGrabber(
        camera,
        reconnect_delay_s=cfg.camera.reconnect_delay_s,
        max_reconnect_attempts=cfg.camera.max_reconnect_attempts,
        lossless=cfg.camera.type == "file",
    )
    grabber.start()

    fps = RateMeter()
    detections: list = []
    infer_ms = 0.0
    processed = 0
    try:
        while True:
            frame = grabber.get(timeout=1.0)
            if frame is None:
                if grabber.finished:
                    logger.info("Source finished")
                    break
                continue

            # Detect every N frames; between runs we reuse the last result.
            # (Boxes lag on skipped frames - Phase 2 tracking interpolates them.)
            if frame.index % cfg.detection.every_n_frames == 0:
                t0 = time.perf_counter()
                detections = detector.detect(frame.image)
                infer_ms = (time.perf_counter() - t0) * 1000

            processed += 1
            fps.tick()
            if processed % 30 == 0:
                logger.info("frames=%d fps=%.1f infer=%.0fms persons=%d",
                            processed, fps.rate, infer_ms, len(detections))

            if not args.headless:
                view = frame.image.copy()
                draw_detections(view, detections)
                draw_hud(view, [f"FPS {fps.rate:.1f}", f"Infer {infer_ms:.0f} ms",
                                f"Persons {len(detections)}", "q = quit"])
                cv2.imshow("Phase 1 - Person Detection", view)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
            if args.max_frames and processed >= args.max_frames:
                break
    except KeyboardInterrupt:
        pass
    finally:
        grabber.stop()
        cv2.destroyAllWindows()
    logger.info("Done. frames=%d avg_fps=%.1f", processed, fps.rate)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())