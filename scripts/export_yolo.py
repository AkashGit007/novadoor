"""Convert the YOLO person model to a format that runs faster on a Raspberry Pi CPU.

    python scripts/export_yolo.py --format ncnn            # recommended for the Pi
    python scripts/export_yolo.py --format onnx

Needs internet the first time (Ultralytics installs the converter). Afterwards set, in config/camera_config.yaml:
    detection:
      model_path: models/yolov8n_ncnn_model      # (printed below)
      image_size: 480                            # must equal the size used here (default: the config's own image_size)
and run scripts/benchmark.py before and after to see the difference.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=None)
    ap.add_argument("--model", default="models/yolov8n.pt")
    ap.add_argument("--format", choices=["ncnn", "onnx"], default="ncnn")
    ap.add_argument("--imgsz", type=int, default=None,
                    help="default: detection.image_size from the config. An exported model has a FIXED size, so it must match")
    args = ap.parse_args()
    from vision.config import load_config
    imgsz = args.imgsz or load_config(args.config).detection.image_size
    if not Path(args.model).is_file():
        print(f"Model not found: {args.model}")
        return 1
    from ultralytics import YOLO
    out = YOLO(args.model).export(format=args.format, imgsz=imgsz)
    print(f"\nExported: {out}")
    print(f"Now set in config/camera_config.yaml:   detection: model_path: {Path(str(out)).as_posix()}   image_size: {imgsz}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
