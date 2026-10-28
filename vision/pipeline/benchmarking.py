"""Timing helpers for scripts/benchmark.py. Standard library only, so they work on any machine."""
from __future__ import annotations

import math
import os
import platform
import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

STAGES = ("decode", "detect", "track", "recognise")


def percentile(values: list[float], q: float) -> float:
    """q in 0..100, linear interpolation between neighbours. Empty list -> 0."""
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * q / 100.0
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def summarise(values_ms: list[float]) -> dict[str, float]:
    n = len(values_ms)
    return {"n": n, "mean": sum(values_ms) / n if n else 0.0, "p50": percentile(values_ms, 50),
            "p95": percentile(values_ms, 95), "max": max(values_ms) if n else 0.0}


class StageTimer:
    """Collects milliseconds per named stage."""

    def __init__(self) -> None:
        self._samples: dict[str, list[float]] = {}

    def record(self, name: str, ms: float) -> None:
        self._samples.setdefault(name, []).append(ms)

    @contextmanager
    def measure(self, name: str):
        t0 = time.perf_counter()
        try:
            yield
        finally:
            self.record(name, (time.perf_counter() - t0) * 1000.0)

    def summary(self) -> dict[str, dict[str, float]]:
        return {name: summarise(v) for name, v in self._samples.items()}


def estimate_fps(means_ms: dict[str, float], every_n_frames: int) -> float:
    """Frames per second the loop can sustain when detection runs on every Nth frame
    (the other frames only coast the tracker, which costs next to nothing)."""
    n = max(1, every_n_frames)
    per_frame = (means_ms.get("decode", 0.0) + means_ms.get("detect", 0.0) / n
                 + means_ms.get("track", 0.0) + means_ms.get("recognise", 0.0))
    return 1000.0 / per_frame if per_frame > 0 else 0.0


def advice(means_ms: dict[str, float], fps: float, target_fps: float, every_n_frames: int) -> list[str]:
    """Plain-language suggestions. Empty when the machine is fast enough."""
    if fps >= target_fps:
        return []
    tips = []
    n = max(1, every_n_frames)
    parts = {"decode": means_ms.get("decode", 0.0), "detect": means_ms.get("detect", 0.0) / n,
             "track": means_ms.get("track", 0.0), "recognise": means_ms.get("recognise", 0.0)}
    total = sum(parts.values()) or 1.0
    worst = max(parts, key=lambda k: parts[k])
    if worst == "detect":
        tips.append("Person detection is the slowest part. Convert the model: scripts/export_yolo.py --format ncnn "
                    "(then set detection.model_path), or lower detection.image_size (e.g. 480 or 416).")
        if n < 4:
            tips.append(f"Raise detection.every_n_frames from {n} to {n + 1} or {n + 2}.")
    elif worst == "recognise":
        tips.append("Face recognition is the slowest part. Check how many people are in the test clip; "
                    "raise identity/recognition settings only after real-door testing.")
    elif worst == "decode":
        tips.append("Reading/resizing frames is the slowest part. Use a lower camera resolution (camera.width/height).")
    tips.append(f"Needed: {target_fps:.0f} fps, estimated: {fps:.1f} fps ({100 * parts[worst] / total:.0f}% of the time goes to {worst}).")
    return tips


def read_cpu_temp_c() -> float | None:
    try:
        return int(Path("/sys/class/thermal/thermal_zone0/temp").read_text().strip()) / 1000.0
    except (OSError, ValueError):
        return None


def parse_throttled(text: str) -> int | None:
    """'throttled=0x50005' -> 0x50005 (output of `vcgencmd get_throttled`)."""
    if "=" not in text:
        return None
    try:
        return int(text.strip().split("=", 1)[1], 16)
    except ValueError:
        return None


def describe_throttled(code: int) -> list[str]:
    """Raspberry Pi firmware flags. Empty list = healthy."""
    flags = {0: "under-voltage right now (weak power supply)", 1: "CPU speed capped right now",
             2: "throttled right now", 3: "temperature limit reached right now",
             16: "under-voltage happened since boot", 17: "CPU speed was capped since boot",
             18: "was throttled since boot", 19: "temperature limit was reached since boot"}
    return [text for bit, text in flags.items() if code & (1 << bit)]


def read_throttled() -> int | None:
    exe = shutil.which("vcgencmd")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "get_throttled"], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_throttled(out)


def system_info() -> dict[str, object]:
    model = ""
    try:
        model = Path("/proc/device-tree/model").read_bytes().decode(errors="ignore").strip("\x00 \n")
    except OSError:
        pass
    return {"host": platform.node(), "os": platform.platform(), "machine": platform.machine(),
            "python": platform.python_version(), "cpu_count": os.cpu_count(), "device_model": model}
