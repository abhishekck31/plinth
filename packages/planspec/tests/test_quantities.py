import pytest
from conftest import square_room_plan

from plinth_planspec import Plan
from plinth_planspec.quantities import RateCard, estimate, estimate_csv, takeoff


def test_box_takeoff_by_hand():
    plan = Plan.model_validate(square_room_plan())
    (lv,) = takeoff(plan)
    # 4 x 3 room, bedroom default floor
    assert sum(lv["floors_m2"].values()) == pytest.approx(12.0)
    assert lv["ceiling_m2"] == pytest.approx(12.0)
    assert lv["skirting_m"] == pytest.approx(14.0)
    # walls are interior by default: two faces each, 14 m x 3 m, less a 0.9 x 2.13 door per face
    assert lv["interior_paint_m2"] == pytest.approx(2 * (14 * 3.0 - 0.9 * 2.13), abs=0.01)
    assert lv["masonry_m3"] == pytest.approx((14 * 3.0 - 0.9 * 2.13) * 0.2, abs=0.001)
    assert lv["doors"] == 1 and lv["windows"] == 0


def test_exterior_walls_paint_one_face_each_side():
    data = square_room_plan()
    for w in data["levels"][0]["walls"]:
        w["kind"] = "exterior"
    (lv,) = takeoff(Plan.model_validate(data))
    net = 14 * 3.0 - 0.9 * 2.13
    assert lv["interior_paint_m2"] == pytest.approx(net, abs=0.01)
    assert lv["exterior_paint_m2"] == pytest.approx(net, abs=0.01)


def test_bathroom_gets_tiles_not_skirting():
    (lv,) = takeoff(Plan.model_validate(square_room_plan(type="bathroom")))
    assert lv["skirting_m"] == 0
    assert lv["wall_tile_m2"] == pytest.approx(14 * 2.1)


def test_estimate_totals_add_up_and_follow_the_rate_card(duplex):
    plan = Plan.model_validate(duplex)
    a = estimate(plan)
    assert a["lines"] and a["total"] > a["subtotal"] > 0
    assert a["subtotal"] == pytest.approx(sum(ln["amount"] for ln in a["lines"]), abs=0.05)
    assert {ln["level"] for ln in a["lines"]} == {lv.name for lv in plan.levels}
    doubled = RateCard(**{**a["rates"], "door": a["rates"]["door"] * 2, "currency": "USD"})
    b = estimate(plan, doubled)
    doors_a = sum(ln["amount"] for ln in a["lines"] if ln["code"] == "DR")
    doors_b = sum(ln["amount"] for ln in b["lines"] if ln["code"] == "DR")
    assert doors_b == pytest.approx(2 * doors_a) and b["currency"] == "USD"
    assert estimate(plan) == a  # same plan, same numbers


def test_feet_plans_measure_in_metres():
    data = square_room_plan()
    data["units"] = "ft"
    (lv,) = takeoff(Plan.model_validate(data))
    assert sum(lv["floors_m2"].values()) == pytest.approx(12 * 0.3048**2, abs=0.01)


def test_csv_has_lines_and_total(duplex):
    est = estimate(Plan.model_validate(duplex))
    text = estimate_csv(est)
    rows = text.strip().splitlines()
    assert rows[0].startswith("Code,Item,Level")
    assert len(rows) == 1 + len(est["lines"]) + 5
    assert rows[-1].endswith(str(est["total"]))


def test_cli_estimate(tmp_path, capsys, duplex):
    import json

    from plinth_planspec.cli import main

    plan = tmp_path / "p.json"
    plan.write_text(json.dumps(duplex))
    rates = tmp_path / "r.json"
    rates.write_text(json.dumps({"currency": "USD", "door": 500}))
    assert main(["estimate", str(plan), "--rates", str(rates)]) == 0
    est = json.loads(capsys.readouterr().out)
    assert est["currency"] == "USD" and {ln["rate"] for ln in est["lines"] if ln["code"] == "DR"} == {500}
    assert main(["estimate", str(plan), "--csv"]) == 0
    assert capsys.readouterr().out.startswith("Code,Item")
