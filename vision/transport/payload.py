"""DoorEvent -> the JSON the backend expects (see contracts/events.py). Uses only the standard library."""
from __future__ import annotations

from datetime import datetime, timezone

from vision.door.events import DoorEvent

KIND_EVENT = "event"
KIND_UNKNOWN = "unknown"
KIND_VISITOR = "visitor"
PATHS = {KIND_EVENT: "/internal/events", KIND_UNKNOWN: "/internal/unknown-events", KIND_VISITOR: "/internal/visitors"}


def to_payload(ev: DoorEvent) -> tuple[str, dict]:
    """Return (kind, payload). An event with an employee code is a movement; without one it is an unknown person."""
    when = datetime.fromtimestamp(ev.occurred_at, tz=timezone.utc).isoformat()
    conf = min(1.0, max(0.0, float(ev.confidence)))
    if ev.employee_code:
        return KIND_EVENT, {"event_uid": ev.event_uid, "employee_code": ev.employee_code, "event_type": ev.direction,
                            "occurred_at": when, "camera_id": ev.camera_id, "track_id": int(ev.track_id), "confidence": conf}
    return KIND_UNKNOWN, {"event_uid": ev.event_uid, "occurred_at": when, "camera_id": ev.camera_id,
                          "direction": ev.direction, "confidence": conf}


def visitor_to_payload(rec: dict) -> tuple[str, dict]:
    """One robot visitor record (a line of data/visitors.jsonl) -> the JSON of POST /internal/visitors.

    Older lines may lack purpose_kind / host: those are sent as null. Only text fields are sent, never audio or images.
    """
    return KIND_VISITOR, {
        "visit_uid": str(rec["visit_uid"]), "occurred_at": str(rec["occurred_at"]),
        "name": rec.get("name"), "purpose": rec.get("purpose"), "purpose_kind": rec.get("purpose_kind"),
        "host": rec.get("host"), "status": str(rec.get("status") or "complete"),
        "event_uid": str(rec.get("event_uid") or ""), "camera_id": str(rec.get("camera_id") or "")}
