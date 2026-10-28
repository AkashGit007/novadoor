import pytest

from vision.detection import BoundingBox


def test_box_geometry():
    b = BoundingBox(10, 20, 50, 120)
    assert (b.width, b.height, b.area) == (40, 100, 4000)
    assert b.center == (30, 70)
    assert b.foot_point == (30, 120)
    assert b.as_int() == (10, 20, 50, 120)


def test_degenerate_box_has_zero_area():
    assert BoundingBox(5, 5, 3, 3).area == 0.0