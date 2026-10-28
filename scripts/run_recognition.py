"""Phase 3 demo: camera -> person detection -> tracking -> face recognition -> identity per track.

    python scripts/run_recognition.py
    python scripts/run_recognition.py --type file --source data/clip.mp4
    python scripts/run_recognition.py --score-log data/scores.csv     # for threshold review
"""
from __future__ import annotations

import argparse
import csv
import logging
import os
import time
from collections import deque

import cv2

from vision.camera import FrameGrabber, create_camera
from vision.config import load_config
from vision.detection import create_detector
from vision.identity import IdentityState
from vision.logging_setup import configure_logging
from vision.pipeline.metrics import RateMeter
from vision.pipeline.overlay import draw_hud, draw_identity_tracks
from vision.pipeline.recognition_setup import build_stage, load_components
from vision.tracking import create_tracker

logger = logging.getLogger("run_recognition")
TRAIL_LENGTH = 40


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase 3: recognition demo")
    ap.add_argument("--config", default=None)
    ap.add_argument("--source", default=None)
    ap.add_argument("--type", default=None, choices=["webcam", "rtsp", "file"])
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--max-frames", type=int, default=0)
    ap.add_argument("--score-log", default=None, help="CSV of every recognition vote (for calibration)")
    args = ap.parse_args()

    configure_logging(os.getenv("LOG_LEVEL", "INFO"))
    cfg = load_config(args.config)
    if args.source is not None:
        cfg.camera.source = int(args.source) if args.source.isdigit() else args.source
    if args.type:
        cfg.camera.type = args.type

    person_detector = create_detector(cfg.detection)
    person_detector.load()
    comps = load_components(cfg)
    if len(comps.gallery) == 0:
        logger.warning("Nobody is enrolled yet, so everyone will be UNKNOWN. Run scripts/enroll_cli.py first.")
    stage = build_stage(cfg, comps)
    tracker = create_tracker(cfg.tracking)
    camera = create_camera(cfg.camera)
    grabber = FrameGrabber(camera, reconnect_delay_s=cfg.camera.reconnect_delay_s,
                           max_reconnect_attempts=cfg.camera.max_reconnect_attempts,
                           lossless=cfg.camera.type == "file")
    grabber.start()
    names = {c: comps.gallery.name_of(c) for c in comps.gallery.codes()}

    log_f = log_w = None
    if args.score_log:
        os.makedirs(os.path.dirname(args.score_log) or ".", exist_ok=True)
        log_f = open(args.score_log, "w", newline="", encoding="utf-8")
        log_w = csv.writer(log_f)
        log_w.writerow(["time", "track_id", "best_code", "score", "second_score", "margin", "accepted"])

    fps = RateMeter()
    trails: dict[int, deque] = {}
    seen_ids: set[int] = set()
    infer_ms = rec_ms = 0.0
    processed = 0
    try:
        while True:
            frame = grabber.get(timeout=1.0)
            if frame is None:
                if grabber.finished:
                    logger.info("Source finished")
                    break
                continue

            if processed % cfg.detection.every_n_frames == 0:   # counts handled frames, not camera frames
                t0 = time.perf_counter()
                tracks = tracker.update(person_detector.detect(frame.image))
                infer_ms = (time.perf_counter() - t0) * 1000
            else:
                tracks = tracker.predict()

            t0 = time.perf_counter()
            before = stage.attempts_total
            identities = stage.process(frame.image, tracks, time.monotonic())
            if stage.attempts_total > before:
                rec_ms = (time.perf_counter() - t0) * 1000
            if log_w:
                for tid, m in stage.last_votes:
                    log_w.writerow([f"{time.time():.3f}", tid, m.employee_code or "", f"{m.score:.4f}",
                                    f"{m.second_score:.4f}", f"{m.margin:.4f}", int(m.accepted)])
            for ev in stage.last_events:
                logger.info("EVENT %s track=%d code=%s (%s) score=%.2f", ev.kind, ev.track_id,
                            ev.employee_code, names.get(ev.employee_code, "?"), ev.score)

            for t in tracks:
                if t.track_id not in seen_ids:
                    seen_ids.add(t.track_id)
                trails.setdefault(t.track_id, deque(maxlen=TRAIL_LENGTH)).append(
                    tuple(round(v) for v in t.box.foot_point))
            for gone in set(trails) - {t.track_id for t in tracks}:
                del trails[gone]

            processed += 1
            fps.tick()
            if processed % 30 == 0:
                locked = sum(1 for i in identities.values() if i.state is IdentityState.LOCKED)
                logger.info("frames=%d fps=%.1f infer=%.0fms recog=%.0fms tracks=%d locked=%d attempts=%d",
                            processed, fps.rate, infer_ms, rec_ms, len(tracks), locked, stage.attempts_total)

            if not args.headless:
                view = frame.image.copy()
                draw_identity_tracks(view, tracks, identities, names, stage.last_quality_note, trails)
                draw_hud(view, [f"FPS {fps.rate:.1f}", f"Person det {infer_ms:.0f} ms",
                                f"Recognition {rec_ms:.0f} ms", f"Enrolled {len(comps.gallery)}", "q = quit"])
                cv2.imshow("Phase 3 - Recognition", view)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
            if args.max_frames and processed >= args.max_frames:
                break
    except KeyboardInterrupt:
        pass
    finally:
        grabber.stop()
        cv2.destroyAllWindows()
        if log_f:
            log_f.close()
    logger.info("Done. frames=%d avg_fps=%.1f", processed, fps.rate)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
