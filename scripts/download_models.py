"""Download the two face models (OpenCV Zoo) into models/.

    python scripts/download_models.py

If your network blocks GitHub, download the two files in a browser and put them in models/ by hand.
"""
from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

BASE = "https://github.com/opencv/opencv_zoo/raw/main/models"
FILES = {
    "face_detection_yunet_2023mar.onnx": f"{BASE}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx": f"{BASE}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
}
MIN_BYTES = 50_000   # sanity check: an HTML error page or git-lfs pointer is far smaller than a model


def main() -> int:
    out = Path("models")
    out.mkdir(exist_ok=True)
    failed = False
    for name, url in FILES.items():
        dest = out / name
        if dest.is_file() and dest.stat().st_size >= MIN_BYTES:
            print(f"OK (already present) {dest}")
            continue
        print(f"Downloading {name} ...")
        try:
            urllib.request.urlretrieve(url, dest)
        except Exception as exc:
            print(f"FAILED: {exc}\n  Manual download: {url}\n  Save it as: {dest.resolve()}")
            failed = True
            continue
        size = dest.stat().st_size
        if size < MIN_BYTES:
            print(f"FAILED: {dest} is only {size} bytes (not a model). Download manually from:\n  {url}")
            dest.unlink(missing_ok=True)
            failed = True
        else:
            print(f"OK {dest} ({size / 1e6:.1f} MB)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
