"""Append one fake door event (happening NOW) to data/events.jsonl, so you can demo the robot without a camera.

    python scripts/send_demo_event.py E001 IN
    python scripts/send_demo_event.py E001 OUT --ago-hours 8      # pretend the arrival was 8 hours ago (the OUT is now)
    python scripts/send_demo_event.py UNKNOWN IN                  # a visitor the robot has never seen

Run `scripts/run_greeter.py` (without --replay) in another window first: the robot only reacts to NEW lines.
Demo events go to the robot's file only. They are NOT sent to the attendance database.
"""
from __future__ import annotations

import argparse
import json
import time
import uuid
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("code", help="employee code like E001, or UNKNOWN")
    ap.add_argument("direction", choices=["IN", "OUT"])
    ap.add_argument("--file", default="data/events.jsonl")
    ap.add_argument("--ago-hours", type=float, default=0.0, help="also write an IN this many hours ago first (for OUT demos)")
    a = ap.parse_args()
    code = None if a.code.upper() == "UNKNOWN" else a.code
    now = time.time()
    lines = []
    if a.ago_hours > 0 and a.direction == "OUT" and code:
        lines.append({"event_uid": "demo-" + uuid.uuid4().hex[:12], "direction": "IN", "employee_code": code,
                      "occurred_at": now - a.ago_hours * 3600, "camera_id": "demo"})
    lines.append({"event_uid": "demo-" + uuid.uuid4().hex[:12], "direction": a.direction, "employee_code": code,
                  "occurred_at": now, "camera_id": "demo"})
    p = Path(a.file)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        for ev in lines:
            f.write(json.dumps(ev) + "\n")
    print(f"Wrote {len(lines)} event(s) to {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
