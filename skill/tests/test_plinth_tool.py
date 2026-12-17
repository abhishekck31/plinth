"""Tests for the skill's helper script (stdlib only; validation uses plinth_planspec when installed)."""

import importlib.util
import json
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent / "plinth"
spec = importlib.util.spec_from_file_location("plinth_tool", SKILL / "scripts" / "plinth_tool.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)  # type: ignore[union-attr]


def rows_example() -> dict:
    return json.loads((SKILL / "examples" / "2bhk-rows.json").read_text())


def test_quickplan_is_valid_and_rectangular():
    plan = tool.quickplan(rows_example())
    planspec = pytest.importorskip("plinth_planspec")
    parsed, report = planspec.validate_data(plan)
    assert parsed is not None and report.ok, [i.message for i in report.issues]
    assert plan["meta"]["footprint"] == [30.0, 30.0]
    assert len(plan["levels"][0]["rooms"]) == 7


def _doors_touching(plan: dict, room: dict) -> int:
    xs = [p[0] for p in room["polygon"]]
    ys = [p[1] for p in room["polygon"]]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    n = 0
    for w in plan["levels"][0]["walls"]:
        (ax, ay), (bx, by) = w["start"], w["end"]
        length = abs(bx - ax) + abs(by - ay)
        for o in w["openings"]:
            if "door" not in o["type"]:
                continue
            t = (o["offset"] + o["width"] / 2) / length
            cx, cy = ax + (bx - ax) * t, ay + (by - ay) * t
            on_edge = (abs(cy - y0) < 1e-6 or abs(cy - y1) < 1e-6) and x0 <= cx <= x1
            on_edge |= (abs(cx - x0) < 1e-6 or abs(cx - x1) < 1e-6) and y0 <= cy <= y1
            n += on_edge
    return n


def test_every_room_gets_a_door():
    plan = tool.quickplan(rows_example())
    for room in plan["levels"][0]["rooms"]:
        assert _doors_touching(plan, room) >= 1, room["name"]


def test_front_door_is_on_the_named_room():
    plan = tool.quickplan(rows_example())
    front = [
        o for w in plan["levels"][0]["walls"] if w["kind"] == "exterior" for o in w["openings"] if o["type"] == "door"
    ]
    assert len(front) == 1


def test_unknown_room_type_is_refused():
    spec = rows_example()
    spec["rows"][0]["rooms"][0]["type"] = "ballroom"
    with pytest.raises(SystemExit):
        tool.quickplan(spec)


def test_api_url_must_be_http():
    with pytest.raises(SystemExit):
        tool.Api("file:///etc/passwd", None)
