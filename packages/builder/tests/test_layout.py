"""Furnishing rules: pure Python, no Blender needed."""

import json
from pathlib import Path

import pytest

from plinth_builder.furniture import CATALOG, furnish
from plinth_builder.furniture.layout import Rect
from plinth_planspec import Plan, resolve
from plinth_planspec import geometry as g

EXAMPLES = Path(__file__).resolve().parents[3] / "examples" / "plans"


def plan(name: str) -> Plan:
    return resolve(Plan.model_validate(json.loads((EXAMPLES / name).read_text())))


def box_plan(room_type: str, w: float = 4.0, h: float = 3.5, door_offset: float = 1.0) -> Plan:
    walls = [
        {"id": "n", "start": [0, 0], "end": [w, 0], "thickness": 0.2},
        {"id": "e", "start": [w, 0], "end": [w, h], "thickness": 0.2},
        {
            "id": "s",
            "start": [w, h],
            "end": [0, h],
            "thickness": 0.2,
            "openings": [{"id": "d", "type": "door", "offset": door_offset, "width": 0.9}],
        },
        {"id": "w", "start": [0, h], "end": [0, 0], "thickness": 0.2},
    ]
    room = {"id": "r", "name": "R", "type": room_type, "polygon": [[0, 0], [w, 0], [w, h], [0, h]]}
    return resolve(
        Plan.model_validate(
            {"name": "t", "units": "m", "levels": [{"id": "L", "name": "L", "walls": walls, "rooms": [room]}]}
        )
    )


def footprint(p) -> Rect:
    w, d, _ = p.size
    if round(p.rotation) % 180:
        w, d = d, w
    x, y = p.position
    return Rect(x - w / 2, y - d / 2, x + w / 2, y + d / 2)


@pytest.mark.parametrize(
    "room_type, expect",
    [
        ("bedroom", {"bed", "wardrobe"}),
        ("master_bedroom", {"bed", "wardrobe"}),
        ("living", {"sofa", "tv_unit"}),
        ("kitchen", {"counter", "sink", "hob"}),
        ("bathroom", {"wc", "vanity"}),
        ("study", {"desk"}),
        ("dining", {"dining_table"}),
    ],
)
def test_room_programs_place_the_essentials(room_type, expect):
    p = box_plan(room_type)
    lv = p.levels[0]
    kinds = {x.kind for x in furnish(lv.rooms[0], lv)}
    assert expect <= kinds


def test_every_placement_uses_a_catalogue_item():
    for name in ("demo-duplex.json", "sample-bungalow-ft.json"):
        p = plan(name)
        for lv in p.levels:
            for r in lv.rooms:
                for x in furnish(r, lv):
                    assert x.kind in CATALOG


def test_floor_items_stay_inside_room_and_do_not_overlap():
    p = plan("demo-duplex.json")
    stacked = {"rug", "sink", "hob", "upper_cabinet"}  # sit on or over other items by design
    for lv in p.levels:
        for r in lv.rooms:
            items = [x for x in furnish(r, lv) if x.kind not in stacked]
            for x in items:
                fp = footprint(x)
                for corner in ((fp.x0, fp.y0), (fp.x1, fp.y0), (fp.x1, fp.y1), (fp.x0, fp.y1)):
                    assert g.point_in_polygon(corner, r.polygon), (r.name, x.kind)
            for i, a in enumerate(items):
                for b in items[i + 1 :]:
                    assert not footprint(a).hits(footprint(b), 0.01), (r.name, a.kind, b.kind)


def test_door_swing_is_kept_clear():
    p = box_plan("bedroom", door_offset=1.0)
    lv = p.levels[0]
    # the door is in the south wall (y = 3.5) between x 2.1 and 3.0 measured from the east end
    door = Rect(4.0 - 1.0 - 0.9, 3.5 - 0.9, 4.0 - 1.0, 3.5)
    for x in furnish(lv.rooms[0], lv):
        assert not footprint(x).hits(door, 0.01), x.kind


def test_furnish_false_and_tiny_rooms_are_left_empty():
    p = box_plan("bedroom", w=0.7, h=0.7)
    lv = p.levels[0]
    assert furnish(lv.rooms[0], lv) == []
    room = box_plan("bedroom").levels[0].rooms[0].model_copy(update={"furnish": False})
    assert furnish(room, box_plan("bedroom").levels[0]) == []


def test_layout_is_deterministic():
    p = plan("demo-duplex.json")
    lv = p.levels[1]
    assert furnish(lv.rooms[0], lv) == furnish(lv.rooms[0], lv)
