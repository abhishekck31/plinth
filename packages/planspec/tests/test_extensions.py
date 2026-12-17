import json
from pathlib import Path

import pytest

from plinth_planspec import Plan
from plinth_planspec.extensions import (
    Drawing,
    Furnisher,
    FurnishRequest,
    FurnishResult,
    PlanDraft,
    PlanReader,
    get_furnisher,
    get_reader,
    register_furnisher,
    register_reader,
)

EXAMPLE = Path(__file__).resolve().parents[3] / "examples" / "plans" / "demo-duplex.json"


class EchoReader:
    name = "test-echo"

    def read(self, drawing: Drawing) -> PlanDraft:
        return PlanDraft(Plan.model_validate(json.loads(drawing.data)))


class SofaFurnisher:
    name = "test-sofa"

    def furnish(self, request: FurnishRequest) -> FurnishResult:
        data = request.plan.model_dump(mode="json")
        room = data["levels"][0]["rooms"][0]
        room["furniture"] = [{"type": "sofa", "position": room["polygon"][0]}]
        return FurnishResult(Plan.model_validate(data))


def test_reader_and_furnisher_round_trip():
    assert isinstance(EchoReader(), PlanReader) and isinstance(SofaFurnisher(), Furnisher)
    register_reader(EchoReader())
    register_furnisher(SofaFurnisher())
    draft = get_reader("test-echo").read(Drawing(EXAMPLE.read_bytes(), "application/json"))
    out = get_furnisher("test-sofa").furnish(FurnishRequest(draft.plan, "one sofa"))
    assert out.plan.levels[0].rooms[0].furniture[0].type == "sofa"


def test_unknown_names_say_what_is_installed():
    with pytest.raises(LookupError, match="installed"):
        get_reader("nope")
