import pytest

from vision.pipeline.benchmarking import (
    StageTimer, advice, describe_throttled, estimate_fps, parse_throttled, percentile, summarise)


def test_percentile_basics():
    assert percentile([], 50) == 0.0
    assert percentile([5.0], 95) == 5.0
    assert percentile([1, 2, 3, 4, 5], 50) == 3
    assert percentile([0, 10], 25) == pytest.approx(2.5)
    assert percentile([3, 1, 2], 100) == 3          # unsorted input is fine


def test_summarise():
    s = summarise([10.0, 20.0, 30.0])
    assert (s["n"], s["mean"], s["p50"], s["max"]) == (3, 20.0, 20.0, 30.0)
    assert summarise([])["mean"] == 0.0


def test_stage_timer_records_and_measures():
    t = StageTimer()
    t.record("detect", 40.0)
    t.record("detect", 60.0)
    with t.measure("track"):
        pass
    s = t.summary()
    assert s["detect"]["mean"] == 50.0 and s["track"]["n"] == 1 and s["track"]["mean"] >= 0.0


def test_estimate_fps_divides_detection_by_every_n():
    means = {"decode": 5.0, "detect": 100.0, "track": 2.0, "recognise": 3.0}
    assert estimate_fps(means, 1) == pytest.approx(1000 / 110)
    assert estimate_fps(means, 2) == pytest.approx(1000 / 60)
    assert estimate_fps(means, 0) == pytest.approx(1000 / 110)    # nonsense N is treated as 1
    assert estimate_fps({}, 2) == 0.0


def test_advice_empty_when_fast_enough():
    assert advice({"detect": 10.0}, fps=20.0, target_fps=8.0, every_n_frames=2) == []


def test_advice_points_at_detection_when_it_dominates():
    tips = advice({"decode": 3.0, "detect": 400.0, "track": 2.0, "recognise": 10.0}, fps=4.0, target_fps=8.0, every_n_frames=2)
    text = " ".join(tips)
    assert "export_yolo" in text and "every_n_frames" in text and "detect" in text


def test_advice_points_at_decode_when_it_dominates():
    tips = advice({"decode": 300.0, "detect": 10.0, "track": 1.0, "recognise": 1.0}, fps=3.0, target_fps=8.0, every_n_frames=2)
    assert any("resolution" in t for t in tips)


def test_parse_and_describe_throttled():
    assert parse_throttled("throttled=0x0\n") == 0
    assert parse_throttled("throttled=0x50005") == 0x50005
    assert parse_throttled("garbage") is None
    assert describe_throttled(0) == []
    flags = describe_throttled(0x50005)
    assert any("under-voltage right now" in f for f in flags) and any("since boot" in f for f in flags)
