import math

import pytest

from ghai import geometry as geo
from ghai.normalize import wall_axis
from ghai.preprocess import Transform


def test_area_orientation_and_centroid():
    sq = [[0, 0], [10, 0], [10, 10], [0, 10]]
    assert geo.area(sq) == 100
    assert geo.signed_area(sq) == -geo.signed_area(list(reversed(sq)))
    assert geo.centroid(sq) == pytest.approx((5, 5))


def test_self_intersection_and_point_in_polygon():
    assert geo.self_intersects([[0, 0], [10, 10], [10, 0], [0, 10]])
    assert not geo.self_intersects([[0, 0], [10, 0], [10, 10], [0, 10]])
    assert geo.point_in_polygon((5, 5), [[0, 0], [10, 0], [10, 10], [0, 10]])
    assert not geo.point_in_polygon((15, 5), [[0, 0], [10, 0], [10, 10], [0, 10]])


def test_min_area_rect_of_a_rotated_band():
    a = math.radians(30)
    ux, uy = math.cos(a), math.sin(a)
    nx, ny = -uy, ux
    L, T = 100, 8
    ring = [[0, 0], [ux * L, uy * L], [ux * L + nx * T, uy * L + ny * T], [nx * T, ny * T]]
    c, length, width, ang = geo.min_area_rect(ring)
    assert length == pytest.approx(L, abs=1e-6) and width == pytest.approx(T, abs=1e-6)
    assert ang == pytest.approx(a, abs=1e-6)


def test_wall_axis_from_polygon():
    line, t = wall_axis([[10, 10], [210, 10], [210, 20], [10, 20]])
    assert t == 10
    assert sorted(line) == [[10, 15], [210, 15]]
    assert wall_axis([[0, 0], [10, 0], [10, 9], [0, 9]]) is None  # not a band: square-ish


def test_box_iou():
    assert geo.iou_boxes([0, 0, 10, 10], [0, 0, 10, 10]) == 1
    assert geo.iou_boxes([0, 0, 10, 10], [5, 0, 15, 10]) == pytest.approx(1 / 3)
    assert geo.iou_boxes([0, 0, 1, 1], [2, 2, 3, 3]) == 0


def test_projection_and_intersection():
    t, d, length = geo.project_on_segment((5, 3), (0, 0), (10, 0))
    assert (t, d, length) == (pytest.approx(5), pytest.approx(3), pytest.approx(10))  # t = distance along the segment
    assert geo.line_intersection((0, 0), (10, 0), (5, -5), (5, 5)) == pytest.approx((5, 0))
    assert geo.line_intersection((0, 0), (10, 0), (0, 1), (10, 1)) is None


def test_preprocess_transform_round_trips_coordinates():
    t = Transform(sourceFile="a.png", sourceSha256="x", sourceWidth=4000, sourceHeight=3000, cropOffset=(120, 80), scale=0.5, metresPerPixelIn=0.005, metresPerPixelOut=0.01)
    wx, wy = t.to_working(1120, 580)
    assert (wx, wy) == (500, 250)
    assert t.to_source(wx, wy) == (1120, 580)
    # A length in metres is the same measured on either image.
    assert 1000 * t.metresPerPixelIn == pytest.approx(500 * t.metresPerPixelOut)


def test_image_to_plan_metres_convention(plan):
    """Pixels (x right, y down) × metresPerPixel = plan metres (x right, z down), like the app."""
    from ghai.to_house import to_house

    res = to_house(plan)
    top = next(w for w in res.house["walls"] if w["start"][1] == w["end"][1] and w["start"][1] < 1)
    # Top wall centre-line at y = 55 px → 1.1 m; house origin at the outer corner (50 px → 1.0 m).
    assert res.origin_m == pytest.approx((1.0, 1.0))
    assert top["start"][1] == pytest.approx(55 * 0.02 - 1.0)
