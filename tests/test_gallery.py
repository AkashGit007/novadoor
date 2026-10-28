import numpy as np

from vision.recognition import EmployeeRecord, Gallery, compute_score_stats

DIM = 16
RNG = np.random.default_rng(1)


def unit(v):
    v = np.asarray(v, np.float32)
    return v / np.linalg.norm(v)


def person(seed, n=5, noise=0.05):
    base = np.random.default_rng(seed).normal(size=DIM)
    return np.stack([unit(base + RNG.normal(scale=noise, size=DIM)) for _ in range(n)])


def make_gallery():
    g = Gallery("m1", DIM)
    g.add_employee(EmployeeRecord("E1", "Alice"), person(10))
    g.add_employee(EmployeeRecord("E2", "Bob"), person(20))
    return g


def test_match_correct_person():
    g = make_gallery()
    probe = person(10, n=1, noise=0.08)[0]
    r = g.match(probe, threshold=0.6, min_margin=0.1)
    assert r.accepted and r.employee_code == "E1" and r.score > 0.9 and r.margin > 0.1


def test_stranger_rejected():
    g = make_gallery()
    r = g.match(person(999, n=1)[0], threshold=0.6, min_margin=0.1)
    assert not r.accepted


def test_margin_rejects_ambiguous():
    g = Gallery("m1", DIM)
    base = np.random.default_rng(5).normal(size=DIM)
    g.add_employee(EmployeeRecord("A", "A"), np.stack([unit(base)]))
    g.add_employee(EmployeeRecord("B", "B"), np.stack([unit(base + 0.01)]))   # near-twin
    r = g.match(unit(base), threshold=0.5, min_margin=0.05)
    assert r.score > 0.99 and not r.accepted


def test_empty_gallery_never_accepts():
    r = Gallery("m1", DIM).match(unit(np.ones(DIM)), 0.3, 0.05)
    assert not r.accepted and r.employee_code is None


def test_single_employee_has_no_margin_penalty():
    g = Gallery("m1", DIM)
    g.add_employee(EmployeeRecord("A", "A"), person(1))
    assert g.match(person(1, n=1)[0], 0.6, 0.2).accepted


def test_replace_and_remove():
    g = make_gallery()
    g.add_employee(EmployeeRecord("E1", "Alice2"), person(30))
    assert len(g) == 2 and g.name_of("E1") == "Alice2"
    assert g.remove("E2") and not g.remove("E2") and g.codes() == ["E1"]


def test_bad_inputs_rejected():
    g = Gallery("m1", DIM)
    for bad in (np.zeros((0, DIM)), np.zeros((2, DIM + 1))):
        try:
            g.add_employee(EmployeeRecord("X", "X"), bad)
            raise AssertionError("should have raised")
        except ValueError:
            pass
    try:
        g.add_employee(EmployeeRecord("../evil", "X"), person(1))
        raise AssertionError("path traversal code accepted")
    except ValueError:
        pass


def test_persistence_roundtrip(tmp_path):
    g = make_gallery()
    for c in g.codes():
        g.save_employee(tmp_path, c)
    g2 = Gallery.load(tmp_path, "m1", DIM)
    assert g2.codes() == ["E1", "E2"] and g2.name_of("E2") == "Bob"
    assert np.allclose(g.samples("E1"), g2.samples("E1"))
    assert g2.match(person(10, n=1)[0], 0.6, 0.1).employee_code == "E1"


def test_model_mismatch_skipped_on_load(tmp_path):
    g = make_gallery()
    g.save_employee(tmp_path, "E1")
    assert len(Gallery.load(tmp_path, "other_model", DIM)) == 0


def test_delete_files(tmp_path):
    g = make_gallery()
    g.save_employee(tmp_path, "E1")
    assert Gallery.delete_employee_files(tmp_path, "E1") and not (tmp_path / "E1").exists()
    assert not Gallery.delete_employee_files(tmp_path, "../x")


def test_score_stats_and_suggestion():
    g = make_gallery()
    s = compute_score_stats(g)
    assert len(s.genuine) == 2 * 10 and len(s.impostor) == 25
    assert s.genuine.min() > s.impostor.max()
    t = s.suggest_threshold()
    assert s.genuine_pass_rate(t) == 1.0 and s.impostor_false_accept_rate(t) == 0.0


def test_no_impostors_gives_no_suggestion():
    g = Gallery("m1", DIM)
    g.add_employee(EmployeeRecord("A", "A"), person(1))
    assert compute_score_stats(g).suggest_threshold() is None
