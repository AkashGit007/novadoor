from vision.config import DoorConfig, IdentityConfig
from vision.detection.base import BoundingBox
from vision.door import CrossingDetector, CrossingEvent, DoorLine, PendingResolver
from vision.identity import IdentityState, TrackIdentity
from vision.tracking.base import Track

FRAME = (800, 600)
# Horizontal door at y=300 from x=100..500. Inside is BELOW the line (larger y).
LINE = DoorLine((100, 300), (500, 300), (300, 450))


def cfg(**kw):
    return DoorConfig(**kw)


def person(tid, x, foot_y, hits=10, since=0):
    return Track(tid, BoundingBox(x - 30, foot_y - 200, x + 30, foot_y), 0.9, hits, 20, since)


def run(det, path, tid=1, x=300, dt=0.1, t0=0.0):
    """Feed a list of foot-y positions; return all crossing events."""
    out = []
    for i, y in enumerate(path):
        out += det.update([person(tid, x, y)], t0 + i * dt, FRAME)
    return out


def walk(y0, y1, step=10):
    n = int(abs(y1 - y0) / step)
    return [y0 + (step if y1 > y0 else -step) * i for i in range(n + 1)]


def test_signed_distance_and_inside_side():
    assert LINE.signed_distance((300, 400)) > 0 > LINE.signed_distance((300, 200))
    flipped = DoorLine((500, 300), (100, 300), (300, 450))       # opposite drawing direction, same inside
    assert flipped.signed_distance((300, 400)) > 0


def test_inside_point_on_line_rejected():
    for args in (((0, 0), (10, 0), (5, 0)), ((0, 0), (0, 0), (5, 5))):
        try:
            DoorLine(*args)
            raise AssertionError("expected ValueError")
        except ValueError:
            pass


def test_walk_in_gives_exactly_one_in():
    ev = run(CrossingDetector(LINE, cfg()), walk(150, 450))
    assert [e.direction for e in ev] == ["IN"]


def test_walk_out_gives_exactly_one_out():
    ev = run(CrossingDetector(LINE, cfg()), walk(450, 150))
    assert [e.direction for e in ev] == ["OUT"]


def test_in_then_out_in_order():
    det = CrossingDetector(LINE, cfg())
    ev = run(det, walk(150, 450) + walk(450, 150), dt=0.2)
    assert [e.direction for e in ev] == ["IN", "OUT"]


def test_jitter_inside_hysteresis_band_is_ignored():
    path = [200] + [300 + d for d in (-20, 15, -10, 20, -15, 10, -20, 20)] * 3
    assert run(CrossingDetector(LINE, cfg(hysteresis_px=25)), path) == []


def test_jitter_creates_event_without_hysteresis():
    path = [200] + [310, 290] * 4
    assert run(CrossingDetector(LINE, cfg(hysteresis_px=0, track_cooldown_s=0)), path) != []


def test_walking_around_the_end_is_not_a_crossing():
    det = CrossingDetector(LINE, cfg())
    out = []
    for i, y in enumerate(walk(150, 450)):                        # x=700 is far beyond the line end (500)
        out += det.update([person(1, 700, y)], i * 0.1, FRAME)
    assert out == []


def test_track_that_starts_inside_makes_no_event():
    assert run(CrossingDetector(LINE, cfg()), [420, 430, 440, 450]) == []


def test_coasting_and_young_tracks_ignored():
    det = CrossingDetector(LINE, cfg(max_coast_frames=3, min_track_hits=3))
    out = []
    for i, y in enumerate(walk(150, 450)):
        out += det.update([person(1, 300, y, since=5)], i * 0.1, FRAME)
        out += det.update([person(2, 300, y, hits=1)], i * 0.1, FRAME)
    assert out == []


def test_flap_within_cooldown_is_suppressed_then_real_exit_counts():
    det = CrossingDetector(LINE, cfg(track_cooldown_s=0.5))
    ev = []
    for t, y in [(0.0, 200), (0.1, 400), (0.2, 200), (0.3, 400)]:        # IN, then a 0.1 s flap back and forth
        ev += det.update([person(1, 300, y)], t, FRAME)
    assert [e.direction for e in ev] == ["IN"]
    ev += det.update([person(1, 300, 200)], 1.0, FRAME)                  # genuine exit later
    assert [e.direction for e in ev] == ["IN", "OUT"]


def test_two_people_crossing_opposite_ways():
    det = CrossingDetector(LINE, cfg())
    ev = []
    for i, (a, b) in enumerate(zip(walk(150, 450), walk(450, 150))):
        ev += det.update([person(1, 200, a), person(2, 400, b)], i * 0.1, FRAME)
    assert sorted((e.track_id, e.direction) for e in ev) == [(1, "IN"), (2, "OUT")]


def test_bottom_edge_falls_back_to_box_centre():
    # Feet cut off at the bottom of the frame: foot point (y=600) would be 'inside' but the centre is not yet.
    det = CrossingDetector(LINE, cfg())
    det.update([person(1, 300, 200)], 0.0, FRAME)
    t = Track(1, BoundingBox(270, 300, 330, 600), 0.9, 10, 20, 0)       # centre y=450 (inside) -> crossing
    assert [e.direction for e in det.update([t], 0.1, FRAME)] == ["IN"]
    det2 = CrossingDetector(LINE, cfg())
    det2.update([person(1, 300, 200)], 0.0, FRAME)
    t2 = Track(1, BoundingBox(270, 0, 330, 600), 0.9, 10, 20, 0)        # centre y=300 -> still in the dead zone
    assert det2.update([t2], 0.1, FRAME) == []


def test_door_rescaled_when_frame_size_changes():
    c = cfg(p1=(100, 300), p2=(500, 300), inside_point=(300, 450), calibrated_frame_size=(800, 600))
    line = DoorLine.from_config(c, (1600, 1200))
    assert line.p1 == (200, 600) and line.inside == (600, 900)
    assert DoorLine.from_config(cfg(), (800, 600)) is None


def test_partial_door_config_rejected():
    try:
        cfg(p1=(0, 0))
    except Exception:
        return
    raise AssertionError("expected validation error")


# ---- resolver -------------------------------------------------------------------------------
def cross(tid=1, direction="IN", t=10.0, wall=1000.0):
    return CrossingEvent(tid, direction, t, wall, (300, 300))


def locked(code, score=0.8):
    return TrackIdentity(IdentityState.LOCKED, code, score, 5)


PENDING = TrackIdentity(IdentityState.PENDING)


def test_known_identity_emits_immediately():
    r = PendingResolver(cfg(), "cam")
    ev = r.process([cross()], {1: locked("E1")}, now=10.0)
    assert len(ev) == 1 and ev[0].employee_code == "E1" and ev[0].reason == "identified"
    assert ev[0].occurred_at == 1000.0 and ev[0].camera_id == "cam"


def test_waits_then_resolves_late_keeping_crossing_time():
    r = PendingResolver(cfg(pending_timeout_s=6), "cam")
    assert r.process([cross()], {1: PENDING}, now=10.0) == [] and r.pending_count == 1
    assert r.process([], {1: PENDING}, now=12.0) == []
    ev = r.process([], {1: locked("E1")}, now=13.0)
    assert ev[0].reason == "identified_late" and ev[0].occurred_at == 1000.0 and ev[0].resolved_after_s == 3.0
    assert r.pending_count == 0


def test_timeout_becomes_unknown():
    r = PendingResolver(cfg(pending_timeout_s=6), "cam")
    r.process([cross()], {1: PENDING}, now=10.0)
    ev = r.process([], {}, now=16.5)                       # track vanished entirely
    assert len(ev) == 1 and ev[0].employee_code is None and ev[0].reason == "unknown_timeout"


def test_duplicate_same_direction_suppressed_but_opposite_allowed():
    r = PendingResolver(cfg(employee_cooldown_s=3), "cam")
    assert len(r.process([cross(1, "IN")], {1: locked("E1")}, now=10.0)) == 1
    assert r.process([cross(2, "IN", t=11.0)], {2: locked("E1")}, now=11.0) == []      # ID switch duplicate
    assert r.suppressed == 1
    assert len(r.process([cross(2, "OUT", t=11.5)], {2: locked("E1")}, now=11.5)) == 1
    assert len(r.process([cross(3, "IN", t=20.0)], {3: locked("E1")}, now=20.0)) == 1  # after cooldown


def test_unknown_events_are_never_suppressed():
    r = PendingResolver(cfg(pending_timeout_s=1), "cam")
    r.process([cross(1), cross(2, t=10.1)], {}, now=10.0)
    ev = r.process([], {}, now=12.0)
    assert len(ev) == 2 and len({e.event_uid for e in ev}) == 2


def test_two_tracks_resolved_independently():
    r = PendingResolver(cfg(), "cam")
    ev = r.process([cross(1), cross(2, "OUT")], {1: locked("A"), 2: PENDING}, now=10.0)
    assert [e.employee_code for e in ev] == ["A"] and r.pending_count == 1


# ---- calibration helper -----------------------------------------------------------------------
def test_build_door_yaml_roundtrips_through_config():
    import sys
    sys.path.insert(0, "scripts")
    from calibrate_door import build_door_yaml

    data = build_door_yaml([(100, 300), (500, 300), (300, 450)], (800, 600), DoorConfig())["door"]
    c = DoorConfig(**{**data, "p1": tuple(data["p1"]), "p2": tuple(data["p2"]),
                      "inside_point": tuple(data["inside_point"]),
                      "calibrated_frame_size": tuple(data["calibrated_frame_size"])})
    assert DoorLine.from_config(c, (800, 600)).signed_distance((300, 400)) > 0


def test_build_door_yaml_rejects_bad_points():
    import sys
    sys.path.insert(0, "scripts")
    from calibrate_door import build_door_yaml

    for pts in ([(1, 1), (2, 2)], [(0, 0), (10, 0), (5, 0)]):
        try:
            build_door_yaml(pts, (800, 600), DoorConfig())
            raise AssertionError("expected ValueError")
        except ValueError:
            pass
