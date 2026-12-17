"""Import a synthetic house drawn as CAD users draw it, from DXF and from PDF."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import synth

from plinth_import import Arc, Drawing, Label, Seg, import_file, recognize
from plinth_import.api import ImportError_
from plinth_import.cli import main
from plinth_import.recognize import room_type
from plinth_planspec.validate import validate_data


def check_house(plan):
    lv = plan["levels"][0]
    walls = {(tuple(w["start"]), tuple(w["end"])): w for w in lv["walls"]}
    assert len(walls) == 5
    ext = [w for w in lv["walls"] if w["kind"] == "exterior"]
    assert len(ext) == 4 and all(w["thickness"] == pytest.approx(0.23, abs=0.005) for w in ext)
    part = walls[((5.0, 0.0), (5.0, 8.0))]
    assert part["kind"] == "interior" and part["thickness"] == pytest.approx(0.115, abs=0.005)
    # the partition's door: 0.9 wide, hinge at the end, opening into the living room
    (door,) = part["openings"]
    assert door["type"] == "door" and door["width"] == pytest.approx(0.9, abs=0.01)
    assert door["offset"] == pytest.approx(4.1, abs=0.01) and door["hinge"] == "end" and door["swing"] == "right"
    front = walls[((0.0, 8.0), (10.0, 8.0))]
    (fd,) = front["openings"]
    assert fd["type"] == "door" and fd["offset"] == pytest.approx(1.5, abs=0.01) and fd["hinge"] == "start"
    left = walls[((0.0, 0.0), (0.0, 8.0))]
    (win,) = left["openings"]
    assert win["type"] == "window" and win["width"] == pytest.approx(1.5, abs=0.01)
    assert walls[((0.0, 0.0), (10.0, 0.0))]["openings"] == []
    rooms = {r["name"]: r for r in lv["rooms"]}
    assert set(rooms) == {"Living Room", "Bedroom"}
    assert rooms["Living Room"]["type"] == "living" and rooms["Bedroom"]["type"] == "bedroom"
    xs = sorted({p[0] for p in rooms["Bedroom"]["polygon"]})
    assert xs == [5.0, 10.0]
    parsed, report = validate_data(plan)
    assert parsed is not None and report.ok, report.to_dict()


def test_dxf_in_millimetres(tmp_path):
    p = tmp_path / "house.dxf"
    synth.write_dxf(p)
    plan = import_file(p)
    check_house(plan)
    src = plan["meta"]["source"]
    assert src["kind"] == "dxf" and src["doors"] == 2 and src["windows"] == 2
    assert any("FURNITURE" in w for w in src["warnings"])  # the sofa-like lines were not walls


def test_dxf_in_metres(tmp_path):
    p = tmp_path / "house.dxf"
    synth.write_dxf(p, unit_scale=1)
    check_house(import_file(p))


def test_vector_pdf_with_inferred_scale(tmp_path):
    p = tmp_path / "house.pdf"
    synth.write_pdf(p, scale=100)
    plan = import_file(p)
    assert plan["meta"]["source"]["scale"].startswith("1:100")
    check_house(plan)


def test_pdf_at_1_to_50_with_given_scale(tmp_path):
    p = tmp_path / "house.pdf"
    synth.write_pdf(p, scale=50)
    check_house(import_file(p, scale=50))


def test_same_drawing_same_plan(tmp_path):
    p = tmp_path / "house.dxf"
    synth.write_dxf(p)
    assert json.dumps(import_file(p)) == json.dumps(import_file(p))


def test_rotated_drawing_still_reads():
    segs, arcs, labels = synth.drawing_lines()
    import math

    c, s = math.cos(0.4), math.sin(0.4)

    def rot(x, y):
        return x * c - y * s, x * s + y * c

    d = Drawing(
        [Seg(*rot(*a), *rot(*b)) for a, b in segs],
        [Arc(*rot(cx, cy), r, a0 + math.degrees(0.4), a1 + math.degrees(0.4)) for cx, cy, r, a0, a1 in arcs],
        [Label(*rot(x, y), t, h) for x, y, t, h in labels],
    )
    plan = recognize(d)
    lv = plan["levels"][0]
    assert len(lv["walls"]) == 5
    assert sum(len(w["openings"]) for w in lv["walls"]) == 4
    assert {r["name"] for r in lv["rooms"]} == {"Living Room", "Bedroom"}


def test_scan_or_wrong_file_is_refused(tmp_path):
    p = tmp_path / "plan.png"
    p.write_bytes(b"\x89PNG")
    with pytest.raises(ImportError_):
        import_file(p)
    empty = tmp_path / "empty.dxf"
    import ezdxf

    ezdxf.new().saveas(empty)
    with pytest.raises(ImportError_):
        import_file(empty)


def test_room_words():
    assert room_type("M.BED") == "master_bedroom"
    assert room_type("KITCHEN") == "kitchen"
    assert room_type("Toilet") == "toilet"
    assert room_type("T&B") == "bathroom"
    assert room_type("POOJA") == "pooja"
    assert room_type("3000") is None


def test_cli_writes_a_valid_plan(tmp_path, capsys):
    p = tmp_path / "house.dxf"
    synth.write_dxf(p)
    out = tmp_path / "plan.json"
    assert main([str(p), "--out", str(out), "--name", "Test house"]) == 0
    plan = json.loads(out.read_text())
    assert plan["name"] == "Test house"
    assert "5 walls, 2 doors, 2 windows" in capsys.readouterr().err
