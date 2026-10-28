"""Measure genuine vs impostor similarity scores and suggest a match threshold.

    python scripts/calibrate_thresholds.py
    python scripts/calibrate_thresholds.py --impostor-images data/other_people     # folder of photos of non-employees

Needs at least 2 enrolled employees (or an impostor image folder) to say anything about impostors.
NOTE: enrollment samples are captured in one session, so these numbers are optimistic. Confirm with
real use: run_recognition.py --score-log data/scores.csv and review the rows for wrong matches.
"""
from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

import cv2
import numpy as np

from vision.config import load_config
from vision.logging_setup import configure_logging
from vision.pipeline.recognition_setup import load_components
from vision.recognition import compute_score_stats

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase 3: threshold calibration")
    ap.add_argument("--config", default=None)
    ap.add_argument("--impostor-images", default=None, help="folder of face photos of people who are NOT enrolled")
    args = ap.parse_args()

    configure_logging(os.getenv("LOG_LEVEL", "WARNING"))
    cfg = load_config(args.config)
    comps = load_components(cfg)
    logging.getLogger().setLevel("INFO")

    extra = []
    if args.impostor_images:
        for p in sorted(Path(args.impostor_images).iterdir()):
            if p.suffix.lower() not in IMG_EXT:
                continue
            img = cv2.imread(str(p))
            faces = comps.detector.detect(img) if img is not None else []
            if not faces:
                print(f"  skipped (no face): {p.name}")
                continue
            face = max(faces, key=lambda f: f.box.area)
            extra.append(comps.embedder.embed(img, face))
        print(f"Impostor images used: {len(extra)}")

    stats = compute_score_stats(comps.gallery, np.stack(extra) if extra else None)
    summary = stats.summary()
    if not summary:
        print("Nothing to analyse: enroll at least one employee with 2+ samples.")
        return 1
    for k, v in summary.items():
        print(f"{k:18} {v:.3f}" if isinstance(v, float) else f"{k:18} {v}")

    thr = cfg.recognition.match_threshold
    print(f"\nCurrent threshold {thr:.3f}: genuine pass rate {stats.genuine_pass_rate(thr):.1%}, "
          f"impostor false-accept rate {stats.impostor_false_accept_rate(thr):.2%}")
    suggestion = stats.suggest_threshold()
    if suggestion is None:
        print("No impostor data yet: enroll a second person or pass --impostor-images. "
              "Until then keep the default (0.363).")
    else:
        print(f"Suggested threshold (just above the highest impostor score): {suggestion:.3f}")
        print(f"  -> genuine pass rate at that value: {stats.genuine_pass_rate(suggestion):.1%}")
        if len(stats.genuine) and suggestion > float(np.percentile(stats.genuine, 5)):
            print("  WARNING: genuine and impostor scores overlap. Improve lighting/enrollment quality "
                  "before trusting recognition.")
        print("Put the chosen value in config/camera_config.yaml under recognition.match_threshold.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
