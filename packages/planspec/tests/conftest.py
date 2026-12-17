import json
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parents[3] / "examples" / "plans"


def load(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


@pytest.fixture
def duplex() -> dict:
    return load("demo-duplex.json")


@pytest.fixture
def sample() -> dict:
    return load("sample-bungalow-ft.json")


def square_room_plan(**room_extra) -> dict:
    walls = [
        {"id": "n", "start": [0, 0], "end": [4, 0], "thickness": 0.2},
        {"id": "e", "start": [4, 0], "end": [4, 3], "thickness": 0.2},
        {
            "id": "s",
            "start": [4, 3],
            "end": [0, 3],
            "thickness": 0.2,
            "openings": [{"id": "d1", "type": "door", "offset": 1.0, "width": 0.9}],
        },
        {"id": "w", "start": [0, 3], "end": [0, 0], "thickness": 0.2},
    ]
    room = {"id": "r1", "name": "Room", "type": "bedroom", "polygon": [[0, 0], [4, 0], [4, 3], [0, 3]], **room_extra}
    return {"name": "Box", "units": "m", "levels": [{"id": "L0", "name": "Ground", "walls": walls, "rooms": [room]}]}
