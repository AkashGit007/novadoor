import numpy as np
import pytest
from pydantic import ValidationError

from vision.config import TrackingConfig
from vision.detection import BoundingBox, Detection
from vision.tracking import create_tracker
from vision.tracking.byte_tracker import associate, iou_matrix


def det(cx, cy, conf=0.9, w=60.0, h=160.0):
    """Detection whose box center is (cx, cy)."""
    return Detection(BoundingBox(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), conf)


@pytest.fixture
def tracker():
    return create_tracker(TrackingConfig())


def test_single_object_keeps_same_id(tracker):
    ids, first_visible = set(), None
    for f in range(30):
        tracks = tracker.update([det(100 + 8 * f, 300)])
        if tracks and first_visible is None:
            first_visible = f
        ids.update(t.track_id for t in tracks)
    assert ids == {1}
    assert first_visible == 1  # confirmed on 2nd hit (min_hits=2)


def test_two_objects_get_distinct_stable_ids(tracker):
    seen = {}
    for f in range(30):
        tracks = tracker.update([det(100 + 5 * f, 200), det(900 - 5 * f, 500)])
        for t in tracks:
            seen.setdefault(round(t.box.center[1]), set()).add(t.track_id)
    assert len(seen[200]) == 1 and len(seen[500]) == 1
    assert seen[200] != seen[500]


def test_predict_follows_motion_between_detections(tracker):
    errors = []
    for f in range(40):
        true_cx = 100 + 10 * f
        if f % 2 == 0:
            tracks = tracker.update([det(true_cx, 300)])
        else:
            tracks = tracker.predict()
            if f > 10:
                assert len(tracks) == 1 and tracks[0].is_coasting
                errors.append(abs(tracks[0].box.center[0] - true_cx))
    assert max(errors) < 3.0


def test_low_confidence_detections_rescue_a_track(tracker):
    for f in range(5):
        tracker.update([det(100 + 5 * f, 300, conf=0.9)])
    for f in range(5, 10):
        tracks = tracker.update([det(100 + 5 * f, 300, conf=0.30)])
        assert [t.track_id for t in tracks] == [1]
        assert tracks[0].frames_since_update == 0


def test_low_confidence_alone_never_creates_a_track(tracker):
    for f in range(10):
        assert tracker.update([det(100, 300, conf=0.30)]) == []


def test_detections_below_low_threshold_are_ignored(tracker):
    for _ in range(10):
        assert tracker.update([det(100, 300, conf=0.10)]) == []


def test_lost_then_recovered_keeps_id(tracker):
    for _ in range(5):
        tracker.update([det(400, 300)])
    for _ in range(12):               # gap longer than max_coast_frames, shorter than lost_buffer
        tracker.update([])
    tracks = tracker.update([det(400, 300)])
    assert [t.track_id for t in tracks] == [1]


def test_track_removed_after_lost_buffer_gets_new_id(tracker):
    for _ in range(5):
        tracker.update([det(400, 300)])
    for _ in range(40):               # > lost_buffer (30)
        tracker.update([])
    tracker.update([det(400, 300)])
    tracks = tracker.update([det(400, 300)])
    assert [t.track_id for t in tracks] == [2]


def test_coasting_track_not_output_after_max_coast(tracker):
    for _ in range(5):
        tracker.update([det(400, 300)])
    outputs = [len(tracker.update([])) for _ in range(15)]
    assert outputs[0] == 1 and outputs[-1] == 0


def test_one_off_false_positive_never_becomes_a_track(tracker):
    assert tracker.update([det(100, 100)]) == []     # tentative
    assert tracker.update([]) == []                  # dropped
    assert tracker.update([det(100, 100)]) == []     # starts over
    tracks = tracker.update([det(100, 100)])
    assert [t.track_id for t in tracks] == [2]       # id 1 was burned by the false positive


def test_reset_clears_everything(tracker):
    for _ in range(5):
        tracker.update([det(100, 100)])
    tracker.reset()
    assert tracker.predict() == []
    tracker.update([det(100, 100)])
    assert [t.track_id for t in tracker.update([det(100, 100)])] == [1]


def test_iou_matrix_values():
    a = np.array([[0, 0, 10, 10]], float)
    b = np.array([[0, 0, 10, 10], [5, 0, 15, 10], [20, 20, 30, 30]], float)
    iou = iou_matrix(a, b)[0]
    assert iou[0] == pytest.approx(1.0)
    assert iou[1] == pytest.approx(1 / 3)
    assert iou[2] == 0.0


def test_associate_respects_threshold_and_handles_empty():
    t = np.array([[0, 0, 10, 10], [100, 100, 110, 110]], float)
    d = np.array([[1, 1, 11, 11]], float)
    matches, ut, ud = associate(t, d, 0.3)
    assert matches == [(0, 0)] and ut == [1] and ud == []
    assert associate(np.zeros((0, 4)), d, 0.3) == ([], [], [0])


def test_config_rejects_inverted_thresholds():
    with pytest.raises(ValidationError):
        TrackingConfig(high_conf=0.3, low_conf=0.5)
