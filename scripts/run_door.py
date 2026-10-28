"""Phase 4 demo: detection -> tracking -> recognition -> door crossing -> IN/OUT events.

    python scripts/run_door.py
    python scripts/run_door.py --type file --source data/door_test.mp4 --headless
Events are printed, drawn on screen, appended to data/events.jsonl, and (with --backend-url) delivered to the
backend through a crash-safe outbox (data/outbox.db) that retries until the backend confirms each event.
Needs a calibrated door: python scripts/calibrate_door.py
    python scripts/run_door.py --backend-url http://127.0.0.1:8000     # SERVICE_API_KEY is read from .env
"""
from __future__ import annotations

import argparse
import logging
import os
import time
from collections import Counter, deque

import cv2
from dotenv import load_dotenv

from vision.camera import FrameGrabber, create_camera
from vision.config import load_config
from vision.detection import create_detector
from vision.door import CrossingDetector, DoorLine, JsonlEventSink, PendingResolver
from vision.logging_setup import configure_logging
from vision.pipeline.metrics import RateMeter
from vision.pipeline.overlay import draw_door, draw_hud, draw_identity_tracks
from vision.pipeline.recognition_setup import build_stage, load_components
from vision.tracking import create_tracker
from vision.transport import EventSender, Outbox

logger = logging.getLogger("run_door")
TRAIL_LENGTH = 40
FLASH_SECONDS = 4.0


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase 4: door crossing demo")
    ap.add_argument("--config", default=None)
    ap.add_argument("--source", default=None)
    ap.add_argument("--type", default=None, choices=["webcam", "rtsp", "file"])
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--max-frames", type=int, default=0)
    ap.add_argument("--events-log", default="data/events.jsonl")
    ap.add_argument("--backend-url", default=None, help="e.g. http://127.0.0.1:8000 (default: BACKEND_URL in .env; omit to log locally only)")
    ap.add_argument("--outbox", default="data/outbox.db")
    args = ap.parse_args()

    load_dotenv()
    configure_logging(os.getenv("LOG_LEVEL", "INFO"))
    cfg = load_config(args.config)
    if args.source is not None:
        cfg.camera.source = int(args.source) if args.source.isdigit() else args.source
    if args.type:
        cfg.camera.type = args.type
    if DoorLine.from_config(cfg.door) is None:
        print("The door is not calibrated yet. Run: python scripts/calibrate_door.py")
        return 1

    person_detector = create_detector(cfg.detection)
    person_detector.load()
    comps = load_components(cfg)
    if len(comps.gallery) == 0:
        logger.warning("Nobody is enrolled: every crossing will be logged as UNKNOWN after the timeout.")
    stage = build_stage(cfg, comps)
    tracker = create_tracker(cfg.tracking)
    resolver = PendingResolver(cfg.door, cfg.camera.id)
    sink = JsonlEventSink(args.events_log)
    sender: EventSender | None = None
    backend_url = args.backend_url or os.getenv("BACKEND_URL")
    if backend_url:
        service_key = os.getenv("SERVICE_API_KEY", "")
        if not service_key:
            print("SERVICE_API_KEY is not set. Run scripts/make_secrets.py, or remove --backend-url.")
            return 1
        sender = EventSender(Outbox(args.outbox), backend_url, service_key)
        sender.start()
    else:
        logger.info("No backend URL given: events are only written to %s", args.events_log)

    def emit(ev) -> None:
        sink.write(ev)
        if sender is not None:
            sender.submit(ev)

    names = {c: comps.gallery.name_of(c) for c in comps.gallery.codes()}

    grabber = FrameGrabber(create_camera(cfg.camera), reconnect_delay_s=cfg.camera.reconnect_delay_s,
                           max_reconnect_attempts=cfg.camera.max_reconnect_attempts,
                           lossless=cfg.camera.type == "file")
    grabber.start()

    fps = RateMeter()
    counts: Counter = Counter()
    trails: dict[int, deque] = {}
    detector_door: CrossingDetector | None = None
    flash, flash_until = None, 0.0
    infer_ms, processed = 0.0, 0
    try:
        while True:
            frame = grabber.get(timeout=1.0)
            if frame is None:
                if grabber.finished:
                    logger.info("Source finished")
                    break
                continue
            h, w = frame.image.shape[:2]
            if detector_door is None:     # build once the real frame size is known (rescales the door if needed)
                detector_door = CrossingDetector(DoorLine.from_config(cfg.door, (w, h)), cfg.door)

            now = time.monotonic()
            if processed % cfg.detection.every_n_frames == 0:
                t0 = time.perf_counter()
                tracks = tracker.update(person_detector.detect(frame.image))
                infer_ms = (time.perf_counter() - t0) * 1000
            else:
                tracks = tracker.predict()

            identities = stage.process(frame.image, tracks, now)
            crossings = detector_door.update(tracks, now, (w, h), wall=time.time())
            for c in crossings:
                logger.info("CROSSING track=%d dir=%s (identity pending)", c.track_id, c.direction)
            for ev in resolver.process(crossings, identities, now):
                emit(ev)
                who = names.get(ev.employee_code, ev.employee_code) if ev.employee_code else "UNKNOWN"
                counts[ev.direction if ev.employee_code else "UNKNOWN"] += 1
                flash, flash_until = f"{who} {ev.direction}", now + FLASH_SECONDS
                logger.info("DOOR_EVENT %s %s track=%d conf=%.2f reason=%s after=%.1fs", who, ev.direction,
                            ev.track_id, ev.confidence, ev.reason, ev.resolved_after_s)
            for t in tracks:
                trails.setdefault(t.track_id, deque(maxlen=TRAIL_LENGTH)).append(
                    tuple(round(v) for v in t.box.foot_point))
            for gone in set(trails) - {t.track_id for t in tracks}:
                del trails[gone]

            processed += 1
            fps.tick()
            if processed % 30 == 0:
                logger.info("frames=%d fps=%.1f infer=%.0fms tracks=%d pending=%d IN=%d OUT=%d UNKNOWN=%d",
                            processed, fps.rate, infer_ms, len(tracks), resolver.pending_count,
                            counts["IN"], counts["OUT"], counts["UNKNOWN"])

            if not args.headless:
                view = frame.image.copy()
                draw_identity_tracks(view, tracks, identities, names, stage.last_quality_note, trails)
                draw_door(view, detector_door.door, cfg.door.hysteresis_px, counts,
                          flash if now < flash_until else None)
                draw_hud(view, [f"FPS {fps.rate:.1f}", f"Pending crossings {resolver.pending_count}", "q = quit"])
                cv2.imshow("Phase 4 - Door", view)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
            if args.max_frames and processed >= args.max_frames:
                break
    except KeyboardInterrupt:
        pass
    finally:
        grabber.stop()
        cv2.destroyAllWindows()
    # flush: anything still waiting for identity is reported as it stands
    for ev in resolver.process([], {}, time.monotonic() + cfg.door.pending_timeout_s + 1):
        emit(ev)
        logger.info("DOOR_EVENT UNKNOWN %s track=%d (flushed at exit)", ev.direction, ev.track_id)
    if sender is not None:
        sender.stop(flush_timeout_s=10.0)
    logger.info("Done. frames=%d IN=%d OUT=%d UNKNOWN=%d suppressed=%d", processed, counts["IN"], counts["OUT"],
                counts["UNKNOWN"], resolver.suppressed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
