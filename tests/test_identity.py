from vision.config import IdentityConfig
from vision.identity import IdentityManager, IdentityState
from vision.recognition.gallery import MatchResult


def hit(code, score=0.8):
    return MatchResult(code, score, 0.1, score - 0.1, True)


def miss(score=0.2):
    return MatchResult("X", score, 0.1, 0.1, False)


def mgr(**kw):
    return IdentityManager(IdentityConfig(**kw))


def feed(m, tid, results, t0=0.0):
    ev = []
    for i, r in enumerate(results):
        ev += m.observe(tid, r, t0 + i)
    return ev


def test_locks_after_k_of_n():
    m = mgr()
    assert feed(m, 1, [hit("A"), hit("A")]) == []
    assert m.get(1).state is IdentityState.PENDING
    ev = feed(m, 1, [hit("A")], t0=2)
    assert [e.kind for e in ev] == ["LOCKED"]
    assert m.get(1).state is IdentityState.LOCKED and m.get(1).employee_code == "A"


def test_single_match_never_locks():
    m = mgr()
    feed(m, 1, [hit("A"), miss(), miss(), miss(), miss()])
    assert m.get(1).state is not IdentityState.LOCKED


def test_mixed_votes_do_not_lock():
    m = mgr()
    feed(m, 1, [hit("A"), hit("B"), hit("A"), hit("B"), hit("C")])
    assert m.get(1).state is not IdentityState.LOCKED


def test_old_votes_slide_out_of_window():
    m = mgr()
    feed(m, 1, [hit("A"), hit("A"), miss(), miss(), miss(), miss(), hit("A")])
    assert m.get(1).state is not IdentityState.LOCKED     # only 1 'A' left in the last 5


def test_unknown_after_enough_rejected_faces():
    m = mgr(unknown_after_votes=4)
    feed(m, 1, [miss()] * 3)
    assert m.get(1).state is IdentityState.PENDING
    feed(m, 1, [miss()], t0=3)
    assert m.get(1).state is IdentityState.UNKNOWN


def test_two_tracks_cannot_hold_same_employee():
    m = mgr()
    feed(m, 1, [hit("A", 0.9)] * 3)
    ev = feed(m, 2, [hit("A", 0.6)] * 3, t0=10)
    assert m.holder_of("A") == 1
    assert m.get(2).state is not IdentityState.LOCKED
    assert [e.kind for e in ev] == ["CONFLICT_LOST"] and ev[-1].track_id == 2


def test_stronger_new_track_takes_over_active_holder():
    m = mgr()
    feed(m, 1, [hit("A", 0.5)] * 3)
    ev = feed(m, 2, [hit("A", 0.9)] * 3, t0=10)
    assert m.holder_of("A") == 2 and m.get(1).state is not IdentityState.LOCKED
    assert {(e.kind, e.track_id) for e in ev} == {("CONFLICT_LOST", 1), ("LOCKED", 2)}


def test_new_track_takes_over_from_vanished_holder():
    m = mgr()
    feed(m, 1, [hit("A", 0.95)] * 3)
    m.prune([2], now=5.0)                      # track 1 no longer visible
    feed(m, 2, [hit("A", 0.5)] * 3, t0=6)      # weaker, but the old holder is gone
    assert m.holder_of("A") == 2


def test_conflict_loser_does_not_keep_retrying_the_same_votes():
    m = mgr()
    feed(m, 1, [hit("A", 0.9)] * 3)
    feed(m, 2, [hit("A", 0.6)] * 3, t0=10)
    assert feed(m, 2, [hit("A", 0.6)], t0=20) == []      # needs fresh k votes again


def test_identity_changes_when_evidence_changes():
    m = mgr()
    feed(m, 1, [hit("A")] * 3)
    ev = feed(m, 1, [hit("B")] * 3, t0=10)
    assert [e.kind for e in ev] == ["CHANGED"] and m.get(1).employee_code == "B"
    assert m.holder_of("A") is None and m.holder_of("B") == 1


def test_lock_survives_frames_without_faces():
    m = mgr()
    feed(m, 1, [hit("A")] * 3)
    for t in range(20):
        m.note_attempt(1, 10 + t)
    assert m.get(1).employee_code == "A"


def test_prune_forgets_old_tracks_and_frees_employee():
    m = mgr(track_ttl_s=5.0)
    feed(m, 1, [hit("A")] * 3)                 # last seen at t=2
    assert m.prune([], now=4.0) == []          # within ttl
    assert m.holder_of("A") == 1
    assert m.prune([], now=8.0) == [1]
    assert m.holder_of("A") is None and m.get(1).state is IdentityState.PENDING


def test_attempt_scheduling():
    m = mgr(min_attempt_interval_s=0.25, reverify_interval_s=3.0, unknown_retry_interval_s=1.0, unknown_after_votes=2)
    assert m.should_attempt(1, 0.0)
    m.note_attempt(1, 0.0)
    assert not m.should_attempt(1, 0.1) and m.should_attempt(1, 0.3)
    feed(m, 2, [hit("A")] * 3, t0=0.0)                         # locked, last attempt t=2
    assert not m.should_attempt(2, 4.0) and m.should_attempt(2, 5.5)
    feed(m, 3, [miss()] * 2, t0=0.0)                           # unknown, last attempt t=1
    assert not m.should_attempt(3, 1.5) and m.should_attempt(3, 2.1)


def test_config_rejects_k_greater_than_n():
    try:
        IdentityConfig(votes_required=6, vote_window=5)
    except Exception:
        return
    raise AssertionError("expected validation error")
