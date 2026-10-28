"""Measure how fast the whole vision pipeline runs on THIS machine (laptop or Raspberry Pi).

    python scripts/benchmark.py --source clips/door_test.mp4
    python scripts/benchmark.py --source clips/door_test.mp4 --frames 500 --target-fps 8

Runs a video file through person detection -> tracking -> face recognition and reports milliseconds per stage,
the frames per second the real loop could sustain, CPU temperature and Raspberry Pi throttling flags.
Run it on the laptop and again on the Pi (same clip, same config) and compare. Results are saved in data/.
Nothing is sent anywhere. The clip may show people: keep it private.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402

from vision.config import load_config  # noqa: E402
from vision.detection import create_detector  # noqa: E402
from vision.pipeline.benchmarking import (  # noqa: E402
    StageTimer, advice, describe_throttled, estimate_fps, read_cpu_temp_c, read_throttled, system_info)
from vision.pipeline.recognition_setup import build_stage, load_components  # noqa: E402
from vision.tracking import create_tracker  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=None)
    ap.add_argument("--source", required=True, help="video file with people walking in it")
    ap.add_argument("--frames", type=int, default=300, help="frames to measure (default 300)")
    ap.add_argument("--warmup", type=int, default=20, help="frames ignored at the start (default 20)")
    ap.add_argument("--target-fps", type=float, default=8.0, help="speed you need (default 8)")
    ap.add_argument("--out", default=None, help="JSON result file (default data/benchmark_<host>.json)")
    args = ap.parse_args()

    if not Path(args.source).is_file():
        print(f"Video not found: {args.source}")
        return 1
    cfg = load_config(args.config)
    info = system_info()
    temp0 = read_cpu_temp_c()

    t0 = time.perf_counter()
    detector = create_detector(cfg.detection)
    detector.load()
    comps = load_components(cfg)
    stage = build_stage(cfg, comps)
    tracker = create_tracker(cfg.tracking)
    load_s = time.perf_counter() - t0
    print(f"Models loaded in {load_s:.1f} s. People enrolled: {len(comps.gallery)}")

    cap = cv2.VideoCapture(args.source)
    if not cap.isOpened():
        print(f"Cannot open the video: {args.source}")
        return 1
    timer = StageTimer()
    seen = 0
    total = args.warmup + args.frames
    t_wall = time.perf_counter()
    while seen < total:
        t = time.perf_counter()
        ok, frame = cap.read()
        if not ok:
            break
        if frame.shape[1] != cfg.camera.width or frame.shape[0] != cfg.camera.height:
            frame = cv2.resize(frame, (cfg.camera.width, cfg.camera.height))   # same size the real camera delivers
        decode_ms = (time.perf_counter() - t) * 1000
        t = time.perf_counter()
        detections = detector.detect(frame)
        detect_ms = (time.perf_counter() - t) * 1000
        t = time.perf_counter()
        tracks = tracker.update(detections)
        track_ms = (time.perf_counter() - t) * 1000
        t = time.perf_counter()
        stage.process(frame, tracks, time.monotonic())
        rec_ms = (time.perf_counter() - t) * 1000
        seen += 1
        if seen > args.warmup:
            for name, ms in (("decode", decode_ms), ("detect", detect_ms), ("track", track_ms), ("recognise", rec_ms)):
                timer.record(name, ms)
    cap.release()
    wall_s = time.perf_counter() - t_wall

    measured = seen - args.warmup
    if measured < 20:
        print(f"Only {max(measured, 0)} frames could be measured: the video is too short. Use a longer clip.")
        return 1

    summary = timer.summary()
    means = {k: v["mean"] for k, v in summary.items()}
    fps = estimate_fps(means, cfg.detection.every_n_frames)
    temp1, thr = read_cpu_temp_c(), read_throttled()

    print(f"\n{'stage':<11}{'mean':>8}{'p50':>8}{'p95':>8}{'max':>8}   (milliseconds per frame, {measured} frames)")
    for name in ("decode", "detect", "track", "recognise"):
        s = summary[name]
        print(f"{name:<11}{s['mean']:>8.1f}{s['p50']:>8.1f}{s['p95']:>8.1f}{s['max']:>8.1f}")
    print(f"\nDetection runs on every {cfg.detection.every_n_frames}. frame (detection.every_n_frames), model {cfg.detection.model_path}, size {cfg.detection.image_size}.")
    print(f"Estimated speed of the real loop: {fps:.1f} frames per second (you need {args.target_fps:.0f}).")
    print("RESULT: " + ("FAST ENOUGH" if fps >= args.target_fps else "TOO SLOW"))
    for tip in advice(means, fps, args.target_fps, cfg.detection.every_n_frames):
        print(" - " + tip)
    if temp0 is not None and temp1 is not None:
        print(f"CPU temperature: {temp0:.0f} C before, {temp1:.0f} C after" + ("  (hot: add a heatsink/fan)" if temp1 >= 80 else ""))
    if thr is not None:
        problems = describe_throttled(thr)
        print("Power/heat check: " + ("OK" if not problems else "; ".join(problems)))

    out = Path(args.out or f"data/benchmark_{info['host']}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"system": info, "model_load_s": round(load_s, 2), "frames": measured, "wall_s": round(wall_s, 1),
                               "stages_ms": summary, "estimated_fps": round(fps, 2), "target_fps": args.target_fps,
                               "every_n_frames": cfg.detection.every_n_frames, "model_path": cfg.detection.model_path,
                               "image_size": cfg.detection.image_size, "enrolled": len(comps.gallery),
                               "cpu_temp_c": [temp0, temp1], "throttled_flags": thr}, indent=2), encoding="utf-8")
    print(f"Saved: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
