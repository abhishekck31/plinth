"""Plinth plan format: the typed model, validation, unit handling and plan drawings."""

from .models import (
    SCHEMA_VERSION,
    Column,
    FloorFinish,
    FurnitureItem,
    Level,
    Opening,
    OpeningType,
    Plan,
    Room,
    RoomType,
    Site,
    StairFlight,
    Style,
    StylePreset,
    Units,
    Wall,
    WallKind,
)
from .summary import summarize
from .svg import render_svg
from .units import resolve, scale_for
from .validate import Issue, Report, validate, validate_data

__all__ = [
    "SCHEMA_VERSION",
    "Column",
    "FloorFinish",
    "FurnitureItem",
    "Issue",
    "Level",
    "Opening",
    "OpeningType",
    "Plan",
    "Report",
    "Room",
    "RoomType",
    "Site",
    "StairFlight",
    "Style",
    "StylePreset",
    "Units",
    "Wall",
    "WallKind",
    "json_schema",
    "render_svg",
    "resolve",
    "scale_for",
    "summarize",
    "validate",
    "validate_data",
]

__version__ = "0.1.0"


def json_schema() -> dict:
    """JSON Schema for the plan format (draft 2020-12)."""
    schema = Plan.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = "https://plinth.dev/schema/plan-1.0.json"
    schema["title"] = "Plinth plan"
    return schema
