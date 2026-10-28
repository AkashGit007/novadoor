from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from contracts.events import Direction, MovementEventIn, UnknownEventIn


def test_valid_event_gets_uid():
    e = MovementEventIn(employee_code="EMP0042", event_type=Direction.IN,
                        occurred_at=datetime.now(timezone.utc),
                        camera_id="c", track_id=3, confidence=0.9)
    assert e.event_uid is not None


def test_naive_datetime_rejected():
    with pytest.raises(ValidationError):
        MovementEventIn(employee_code="EMP0042", event_type="IN", occurred_at=datetime.now(),
                        camera_id="c", track_id=3, confidence=0.9)


def test_empty_code_rejected():
    with pytest.raises(ValidationError):
        MovementEventIn(employee_code="", event_type="IN", occurred_at=datetime.now(timezone.utc),
                        camera_id="c", track_id=3, confidence=0.9)


def test_confidence_out_of_range_rejected():
    with pytest.raises(ValidationError):
        MovementEventIn(employee_code="E1", event_type="OUT", occurred_at=datetime.now(timezone.utc),
                        camera_id="c", track_id=3, confidence=1.5)


def test_unknown_event_direction_optional():
    e = UnknownEventIn(occurred_at=datetime.now(timezone.utc), camera_id="c")
    assert e.direction is None and e.confidence == 0.0
