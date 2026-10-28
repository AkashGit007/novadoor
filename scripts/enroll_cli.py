"""Enroll an employee's face from the webcam, a video file, or a folder of photos.

    python scripts/enroll_cli.py --code E001 --name "Akash Kumar" --department Engineering            # webcam
    python scripts/enroll_cli.py --code E002 --name "Priya S" --from-video clips\\priya.mp4            # video file
    python scripts/enroll_cli.py --code E003 --name "Ravi K" --from-photos photos\\ravi\\                # photo folder
    python scripts/enroll_cli.py --code E003 --from-photos more_photos\\ --append                      # add samples later
    python scripts/enroll_cli.py --code E002 --from-video clips\\priya.mp4 --dry-run                   # check only, save nothing
    python scripts/enroll_cli.py --list
    python scripts/enroll_cli.py --delete E001

Only embeddings (numbers) are stored. Photos and video frames are never copied or saved by this tool.
Get the employee's consent first.
"""
from __future__ import annotations

import argparse
import logging
import os
import time

import numpy as np

from vision.config import load_config
from vision.logging_setup import configure_logging
from vision.pipeline.recognition_setup import load_components
from vision.recognition import EmployeeRecord, Gallery
from vision.recognition.enrollment import (
    collect_candidates, find_lookalike, iter_photo_frames, iter_video_frames, merge_samples, select_diverse)

logger = logging.getLogger("enroll_cli")
CAPTURE_INTERVAL_S = 0.4
GUIDE = ["Look straight at the camera", "Turn your head slightly LEFT", "Turn your head slightly RIGHT",
         "Tilt your chin slightly UP", "Tilt your chin slightly DOWN"]
MIN_SAMPLES = 5
MAX_SAMPLES = 50


def capture_from_webcam(args, cfg, comps) -> np.ndarray | None:
    """Original live enrollment (unchanged behaviour). Returns samples, or None if cancelled/incomplete."""
    import cv2

    from vision.camera import FrameGrabber, create_camera
    from vision.pipeline.overlay import draw_hud

    if args.source is not None:
        cfg.camera.source = int(args.source) if args.source.isdigit() else args.source
    camera = create_camera(cfg.camera)
    grabber = FrameGrabber(camera, reconnect_delay_s=cfg.camera.reconnect_delay_s,
                           max_reconnect_attempts=cfg.camera.max_reconnect_attempts)
    grabber.start()
    samples: list[np.ndarray] = []
    last_capture = 0.0
    cancelled = False
    try:
        while len(samples) < args.samples:
            frame = grabber.get(timeout=1.0)
            if frame is None:
                if grabber.finished:
                    break
                continue
            view = frame.image.copy()
            faces = comps.detector.detect(frame.image)
            lines = [f"Enrolling {args.name} ({args.code})  {len(samples)}/{args.samples}",
                     GUIDE[min(len(GUIDE) - 1, len(samples) * len(GUIDE) // args.samples)], "q = cancel"]
            color = (0, 0, 230)
            if len(faces) == 0:
                lines.append("No face found")
            elif len(faces) > 1:
                lines.append("More than one face: only one person in view")
            else:
                face = faces[0]
                q = comps.quality.check(frame.image, face)
                m = q.metrics
                lines.append(f"size={m['face_px']:.0f}px sharp={m['sharpness']:.0f} "
                             f"bright={m['brightness']:.0f} yaw={m['yaw']:.2f} roll={m['roll']:.0f}")
                if q.ok:
                    color = (60, 200, 60)
                    now = time.monotonic()
                    if now - last_capture >= CAPTURE_INTERVAL_S:
                        emb = comps.embedder.embed(frame.image, face)
                        if samples and float(np.max(np.stack(samples) @ emb)) > args.min_diff:
                            lines.append("Move your head a little (too similar to previous samples)")
                        else:
                            samples.append(emb)
                            last_capture = now
                else:
                    lines.append("Rejected: " + ", ".join(q.reasons))
                x1, y1, x2, y2 = face.box.as_int()
                cv2.rectangle(view, (x1, y1), (x2, y2), color, 2)
            draw_hud(view, lines)
            cv2.imshow("Enrollment", view)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                cancelled = True
                break
    finally:
        grabber.stop()
        cv2.destroyAllWindows()
    if cancelled or len(samples) < args.samples:
        print(f"Not saved: collected {len(samples)}/{args.samples} samples.")
        return None
    return np.stack(samples)


def capture_from_media(args, comps) -> np.ndarray | None:
    """Scan a video or photo folder, keep only good single-face frames, pick a varied subset."""
    if args.from_video:
        frames = iter_video_frames(args.from_video, every_s=args.every_s)
        what = f"video {args.from_video}"
    else:
        frames = iter_photo_frames(args.from_photos)
        what = f"photo folder {args.from_photos}"
    print(f"Scanning {what} ...")
    cands, stats = collect_candidates(
        frames, comps.detector, comps.embedder, comps.quality,
        dominant_ratio=args.dominant_ratio,
        progress=lambda s: print(f"  ... {s.frames_seen} looked at, {s.accepted} usable", end="\r"))
    print(" " * 60, end="\r")
    print(stats.summary())
    if stats.frames_seen == 0:
        print("Nothing to read: no images/frames were found.")
        return None
    existing = None
    if args.append and args.code in comps.gallery.codes():
        existing = comps.gallery.samples(args.code)
    chosen = select_diverse(cands, args.samples, args.min_diff, existing=existing)
    if len(chosen) < MIN_SAMPLES and not (args.append and existing is not None and len(chosen) > 0):
        print(f"Not saved: only {len(chosen)} varied, usable face(s) found (need at least {MIN_SAMPLES}).")
        _hint(stats)
        return None
    print(f"Selected {len(chosen)} varied sample(s) from {len(cands)} usable face(s).")
    return chosen


def _hint(stats) -> None:
    if stats.multi_face > stats.accepted:
        print("Hint: many frames had several faces of similar size. Make sure only this person is near the camera, "
              "and nothing like a poster or mirror shows a second face. Run scripts/inspect_clip.py to SEE what is detected.")
    if stats.rejected:
        top = stats.rejected.most_common(1)[0][0]
        print(f"Hint: most rejections were '{top}'. Use sharper, front-facing, well-lit footage "
              f"(see quality: in config).")
    if stats.no_face > stats.frames_seen / 2:
        print("Hint: no face found in most frames. Is the face large enough in the picture?")


def main() -> int:
    ap = argparse.ArgumentParser(description="Face enrollment (webcam, video file, or photo folder)")
    ap.add_argument("--config", default=None)
    ap.add_argument("--code", help="unique employee code, e.g. E001")
    ap.add_argument("--name")
    ap.add_argument("--department", default="")
    ap.add_argument("--samples", type=int, default=15)
    ap.add_argument("--source", default=None, help="webcam index or stream URL (live enrollment only)")
    ap.add_argument("--from-video", metavar="FILE", help="enroll from a recorded video of the person")
    ap.add_argument("--from-photos", metavar="DIR", help="enroll from a folder of photos of the person")
    ap.add_argument("--every-s", type=float, default=0.4, help="video: look at one frame every N seconds")
    ap.add_argument("--dominant-ratio", type=float, default=2.5,
                    help="media: if several faces are visible, use the largest when it is at least this many times "
                         "bigger (by area) than the next. 0 = skip every frame with several faces")
    ap.add_argument("--append", action="store_true", help="add to the person's existing samples instead of replacing")
    ap.add_argument("--dry-run", action="store_true", help="media only: report what would be saved, save nothing")
    ap.add_argument("--min-diff", type=float, default=0.96,
                    help="skip a face if it is more similar than this to an already chosen sample")
    ap.add_argument("--yes", action="store_true", help="skip the consent confirmation prompt")
    ap.add_argument("--force", action="store_true", help="enroll even if the face matches another employee")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--delete", metavar="CODE")
    args = ap.parse_args()

    configure_logging(os.getenv("LOG_LEVEL", "INFO"))
    cfg = load_config(args.config)
    root = cfg.recognition.gallery_dir

    if args.delete:
        ok = Gallery.delete_employee_files(root, args.delete)
        print(f"Deleted {args.delete}" if ok else f"No enrollment found for {args.delete}")
        return 0 if ok else 1

    if args.from_video and args.from_photos:
        ap.error("use --from-video OR --from-photos, not both")
    media = bool(args.from_video or args.from_photos)
    if args.dry_run and not media:
        ap.error("--dry-run only works with --from-video / --from-photos")

    comps = load_components(cfg)
    gallery = comps.gallery
    if args.list:
        for code in gallery.codes():
            rec = gallery.record(code)
            print(f"{code:12} {rec.name:25} {rec.department:15} samples={len(gallery.samples(code))}")
        print(f"{len(gallery)} employee(s) enrolled")
        return 0

    if not args.code:
        ap.error("--code is required for enrollment")
    existing_rec = gallery.record(args.code)
    if not args.name and not (args.append and existing_rec):
        ap.error("--name is required for enrollment (it may be omitted only with --append for an enrolled person)")
    if not MIN_SAMPLES <= args.samples <= MAX_SAMPLES:
        ap.error(f"--samples must be between {MIN_SAMPLES} and {MAX_SAMPLES}")
    if args.append and args.code not in gallery.codes():
        print(f"Note: {args.code} is not enrolled yet, so --append will simply create the enrollment.")
    elif args.code in gallery.codes() and not args.append and not args.dry_run:
        print(f"{args.code} is already enrolled; continuing will REPLACE their samples (use --append to add instead).")
    if not args.yes and not args.dry_run:
        print("Face embeddings are biometric data. Confirm the employee has been informed and has consented.")
        if input("Type 'yes' to continue: ").strip().lower() != "yes":
            print("Cancelled.")
            return 1

    try:
        emb = capture_from_media(args, comps) if media else capture_from_webcam(args, cfg, comps)
    except (FileNotFoundError, RuntimeError) as exc:
        print(f"ERROR: {exc}")
        return 1
    if emb is None or len(emb) == 0:
        return 1

    name = args.name or existing_rec.name
    dept = args.department or (existing_rec.department if existing_rec else "")
    new_count = len(emb)
    if args.append and args.code in gallery.codes():
        emb = merge_samples(gallery.samples(args.code), emb, MAX_SAMPLES)

    look = find_lookalike(gallery, args.code, emb, cfg.recognition.match_threshold)
    if look and not args.force:
        c, s = look
        print(f"NOT SAVED: this face looks like {c} ({gallery.name_of(c)}), similarity {s:.2f}. "
              "Use --force if this is intentional (e.g. twins) or if the threshold is too low.")
        return 1

    sims = emb @ emb.T
    spread = float(sims[np.triu_indices(len(emb), k=1)].mean()) if len(emb) > 1 else 1.0
    if args.dry_run:
        print(f"DRY RUN: would save {len(emb)} sample(s) for {args.code} ({name}). Nothing was written.")
        print(f"Mean similarity between samples: {spread:.2f}")
        return 0

    gallery.add_employee(EmployeeRecord(args.code, name, dept), emb)
    gallery.save_employee(root, args.code)
    verb = f"Added {new_count} (total {len(emb)})" if args.append else f"Saved {len(emb)}"
    print(f"{verb} sample(s) for {args.code} ({name}) in {root}/{args.code}")
    print(f"Mean similarity between samples: {spread:.2f} (higher = more consistent)")
    if len(emb) < 8:
        print("Tip: fewer than 8 samples is thin. Add more with --append (different light or angles).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
