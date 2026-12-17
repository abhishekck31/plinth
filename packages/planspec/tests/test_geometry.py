import pytest
from conftest import square_room_plan

from plinth_planspec import Plan, render_svg, resolve, summarize
from plinth_planspec import geometry as g
from plinth_planspec.models import Wall


def wall(id, a, b, t=0.2):
    return Wall(id=id, start=a, end=b, thickness=t)


def test_area_and_centroid():
    sq = [(0, 0), (2, 0), (2, 2), (0, 2)]
    assert g.area(sq) == pytest.approx(4)
    assert g.centroid(sq) == pytest.approx((1, 1))


def test_label_point_inside_l_shape():
    ell = [(0, 0), (4, 0), (4, 1), (1, 1), (1, 4), (0, 4)]
    p = g.polygon_label_point(ell)
    assert g.point_in_polygon(p, ell)


def test_l_corner_join_extends_primary_and_trims_other():
    a = wall("a", (0, 0), (4, 0), 0.3)
    b = wall("b", (4, 0), (4, 3), 0.2)
    j = g.wall_joins([a, b])
    # the thicker wall runs through the corner, the thinner one stops at its face
    assert j["a"].end == pytest.approx(0.1)
    assert j["b"].start == pytest.approx(-0.15)


def test_t_junction_trims_stem_only():
    host = wall("host", (0, 0), (6, 0), 0.3)
    stem = wall("stem", (3, 0), (3, 3), 0.1)
    j = g.wall_joins([host, stem])
    assert j["host"].start == 0 and j["host"].end == 0
    assert j["stem"].start == pytest.approx(-0.15)


def test_outside_side_of_exterior_wall():
    plan = Plan.model_validate(square_room_plan())
    lv = plan.levels[0]
    north = lv.walls[0]  # runs +x along y=0; the room is below it on the page (+y)
    assert g.wall_outside_side(north, lv.rooms) == "left"


def test_resolve_converts_feet_to_metres(sample):
    plan = Plan.model_validate(sample)
    rp = resolve(plan)
    w0, r0 = plan.levels[0].walls[0], rp.levels[0].walls[0]
    assert r0.thickness == pytest.approx(w0.thickness * 0.3048)
    assert rp.levels[0].height == pytest.approx(plan.levels[0].height * 0.3048)
    for w in rp.levels[0].walls:
        for o in w.openings:
            assert o.head is not None and o.sill is not None


def test_summary_and_svg(duplex):
    plan = Plan.model_validate(duplex)
    s = summarize(plan)
    assert sum(len(lv["rooms"]) for lv in s["levels"]) == sum(len(lv.rooms) for lv in plan.levels)
    assert s["room_area_m2"] > 100
    svg = render_svg(plan, plan.levels[0].id)
    assert svg.startswith("<svg") and "</svg>" in svg
    assert "LIVING" in svg
