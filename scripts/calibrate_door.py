"""Draw the door line on a live camera frame and save it to config/door.yaml.

    python scripts/calibrate_door.py
    python scripts/calibrate_door.py --image data/frame.png        # calibrate on a saved picture instead

Steps in the window:
  SPACE  freeze the current frame (press again to unfreeze)
  click  1) one end of the door line   2) the other end   3) a floor point on the INSIDE of the door
  s      save     r  reset points     q  quit without saving

Draw the line ON THE FLOOR where people's feet cross the doorway, not on the door frame in the air.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

import cv2
import yaml

from vision.camera import FrameGrabber, create_camera
from vision.config import DoorConfig, load_config
from vision.door import DoorLine
from vision.logging_setup import configure_logging
from vision.pipeline.overlay import draw_door, draw_hud

STEPS = ["Click END 1 of the door line (on the floor)", "Click END 2 of the door line",
         "Click a floor point INSIDE the office", "Check the picture, then press s to save"]


def build_door_yaml(points: list[tuple[int, int]], frame_size: tuple[int, int], existing: DoorConfig) -> dict:
    """Pure function (unit tested): validates the 3 clicked points and returns the YAML structure."""
    if len(points) != 3:
        raise ValueError("need exactly 3 points: line end 1, line end 2, inside point")
    DoorLine(tuple(map(float, points[0])), tuple(map(float, points[1])), tuple(map(float, points[2])))
    return {"door": {
        "p1": [int(v) for v in points[0]], "p2": [int(v) for v in points[1]],
        "inside_point": [int(v) for v in points[2]],
        "calibrated_frame_size": [int(frame_size[0]), int(frame_size[1])],
        "hysteresis_px": existing.hysteresis_px, "end_margin_px": existing.end_margin_px,
        "track_cooldown_s": existing.track_cooldown_s, "employee_cooldown_s": existing.employee_cooldown_s,
        "pending_timeout_s": existing.pending_timeout_s,
    }}


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase 4: door calibration")
    ap.add_argument("--config", default=None)
    ap.add_argument("--image", default=None)
    args = ap.parse_args()
    configure_logging(os.getenv("LOG_LEVEL", "INFO"))
    cfg = load_config(args.config)
    cfg_dir = Path(args.config).parent if args.config else Path("config")
    out_path = cfg_dir / "door.yaml"

    grabber = None
    still = None
    if args.image:
        still = cv2.imread(args.image)
        if still is None:
            print(f"Cannot read image: {args.image}")
            return 1
    else:
        grabber = FrameGrabber(create_camera(cfg.camera), reconnect_delay_s=cfg.camera.reconnect_delay_s,
                               max_reconnect_attempts=cfg.camera.max_reconnect_attempts)
        grabber.start()

    points: list[tuple[int, int]] = []
    state = {"frozen": still is not None, "frame": still}

    def on_mouse(event, x, y, _flags, _param):
        if event == cv2.EVENT_LBUTTONDOWN and len(points) < 3:
            points.append((x, y))

    cv2.namedWindow("Door calibration")
    cv2.setMouseCallback("Door calibration", on_mouse)
    saved = False
    try:
        while True:
            if not state["frozen"] and grabber is not None:
                f = grabber.get(timeout=0.5)
                if f is not None:
                    state["frame"] = f.image
            if state["frame"] is None:
                cv2.waitKey(30)
                continue
            view = state["frame"].copy()
            h, w = view.shape[:2]
            for p in points:
                cv2.circle(view, p, 6, (0, 255, 255), -1)
            if len(points) >= 2:
                cv2.line(view, points[0], points[1], (0, 255, 255), 2)
            if len(points) == 3:
                try:
                    draw_door(view, DoorLine(tuple(map(float, points[0])), tuple(map(float, points[1])),
                                            tuple(map(float, points[2]))), cfg.door.hysteresis_px)
                except ValueError as exc:
                    points.pop()
                    print(f"Bad point: {exc}")
            lines = [STEPS[min(len(points), 3)], f"frame {w}x{h}   SPACE freeze/unfreeze   r reset   q quit"]
            if state["frozen"]:
                lines.append("FROZEN")
            draw_hud(view, lines)
            cv2.imshow("Door calibration", view)
            key = cv2.waitKey(30) & 0xFF
            if key == ord("q"):
                break
            if key == ord(" ") and not args.image:
                state["frozen"] = not state["frozen"]
            if key == ord("r"):
                points.clear()
            if key == ord("s") and len(points) == 3:
                data = build_door_yaml(points, (w, h), cfg.door)
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text("# Written by scripts/calibrate_door.py\n" + yaml.safe_dump(data, sort_keys=False),
                                    encoding="utf-8")
                print(f"Saved {out_path}")
                saved = True
                break
    finally:
        if grabber:
            grabber.stop()
        cv2.destroyAllWindows()
    return 0 if saved else 1


if __name__ == "__main__":
    raise SystemExit(main())
