import copy

from conftest import square_room_plan

from plinth_planspec import Plan, json_schema, validate, validate_data


def codes(report):
    return {i.code for i in report.issues}


def test_examples_are_clean(duplex, sample):
    for data in (duplex, sample):
        plan, report = validate_data(data)
        assert plan is not None
        assert report.ok, report.to_dict()
        assert not report.warnings


def test_schema_errors_are_reported_not_raised():
    plan, report = validate_data({"name": "x", "levels": []})
    assert plan is None
    assert not report.ok
    assert codes(report) == {"schema"}


def test_unknown_fields_are_rejected():
    data = square_room_plan()
    data["levels"][0]["walls"][0]["colour"] = "red"
    plan, report = validate_data(data)
    assert plan is None and not report.ok


def test_duplicate_ids_rejected():
    data = square_room_plan()
    data["levels"][0]["walls"][1]["id"] = "n"
    plan, _ = validate_data(data)
    assert plan is None


def test_opening_past_wall_end():
    data = square_room_plan()
    data["levels"][0]["walls"][2]["openings"][0]["offset"] = 3.5
    report = validate(Plan.model_validate(data))
    assert "opening_outside_wall" in codes(report)


def test_overlapping_openings():
    data = square_room_plan()
    ops = data["levels"][0]["walls"][2]["openings"]
    ops.append({"id": "w1", "type": "window", "offset": 1.5, "width": 1.0})
    report = validate(Plan.model_validate(data))
    assert "openings_overlap" in codes(report)


def test_self_intersecting_room():
    data = square_room_plan(polygon=[[0, 0], [4, 3], [4, 0], [0, 3]])
    report = validate(Plan.model_validate(data))
    assert "room_self_intersects" in codes(report)


def test_overlapping_rooms_warn_only():
    data = square_room_plan()
    other = copy.deepcopy(data["levels"][0]["rooms"][0])
    other.update(id="r2", polygon=[[1, 1], [3, 1], [3, 2], [1, 2]])
    data["levels"][0]["rooms"].append(other)
    report = validate(Plan.model_validate(data))
    assert report.ok
    assert "rooms_overlap" in codes(report)


def test_json_schema_round_trip():
    schema = json_schema()
    assert schema["title"] == "Plinth plan"
    assert "levels" in schema["properties"]
