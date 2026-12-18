"""Typed model of a Plinth floor plan.

A plan is a list of levels. Each level holds walls (centre lines with a
thickness), openings hosted on those walls, rooms (closed polygons), columns
and stair flights. Every length is in the plan's ``units`` (feet or metres).

Coordinates follow the drawing convention: ``x`` grows to the right and ``y``
grows *down* the page, exactly as a plan is drawn on paper or in SVG. The
builder maps plan ``(x, y)`` to glTF ``(x, height, y)``, so a plan reads the
same way from above in the 3D viewer.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION: Literal["1.0"] = "1.0"

Point = tuple[float, float]
Id = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")]
Length = Annotated[float, Field(gt=0, le=10_000)]
Hex = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Units(StrEnum):
    FEET = "ft"
    METRES = "m"


class OpeningType(StrEnum):
    DOOR = "door"
    SLIDING_DOOR = "sliding_door"
    WINDOW = "window"
    OPENING = "opening"  # a framed gap with no leaf (arch, passage)


class WallKind(StrEnum):
    EXTERIOR = "exterior"
    INTERIOR = "interior"
    PARAPET = "parapet"  # low wall on a balcony or terrace edge


class RoomType(StrEnum):
    LIVING = "living"
    DINING = "dining"
    KITCHEN = "kitchen"
    BEDROOM = "bedroom"
    MASTER_BEDROOM = "master_bedroom"
    KIDS_BEDROOM = "kids_bedroom"
    BATHROOM = "bathroom"
    TOILET = "toilet"
    STUDY = "study"
    BALCONY = "balcony"
    UTILITY = "utility"
    FOYER = "foyer"
    CORRIDOR = "corridor"
    POOJA = "pooja"
    STORE = "store"
    STAIRCASE = "staircase"
    PARKING = "parking"
    TERRACE = "terrace"
    OTHER = "other"


class FloorFinish(StrEnum):
    MARBLE = "marble"
    WOOD = "wood"
    TILE = "tile"
    BATH_TILE = "bath_tile"
    STONE = "stone"
    OUTDOOR = "outdoor"
    CONCRETE = "concrete"
    CARPET = "carpet"


class StylePreset(StrEnum):
    WARM_MODERN = "warm-modern"
    MINIMAL = "minimal"
    EARTHY = "earthy"
    MONOCHROME = "monochrome"


class Opening(_Model):
    """A door, window or plain opening cut into its host wall.

    ``offset`` is measured along the wall from its ``start`` point to the near
    edge of the opening. ``hinge`` names which end of the opening (towards the
    wall's start or end) carries the hinge. ``swing`` names the side of the
    wall the leaf opens into, looking along the wall from start to end.
    """

    id: Id
    type: OpeningType
    offset: float = Field(ge=0)
    width: Length
    sill: float | None = Field(default=None, ge=0, description="Bottom of the opening above the floor.")
    head: float | None = Field(default=None, gt=0, description="Top of the opening above the floor.")
    hinge: Literal["start", "end"] = "start"
    swing: Literal["left", "right"] = "left"
    leaves: Literal[1, 2] = 1
    panes: int = Field(default=2, ge=1, le=8)
    open_angle: float = Field(default=70, ge=0, le=180, description="How far a door leaf is shown open, in degrees.")
    finish: str | None = Field(default=None, max_length=32, description="Optional material key, e.g. 'teak'.")


class Wall(_Model):
    id: Id
    start: Point
    end: Point
    thickness: Length
    height: float | None = Field(default=None, gt=0, description="Defaults to the level height.")
    base: float = Field(default=0, description="Bottom of the wall above the level's floor.")
    kind: WallKind = WallKind.INTERIOR
    openings: list[Opening] = Field(default_factory=list)


class FurnitureItem(_Model):
    type: str = Field(min_length=1, max_length=48, description="A key from the furniture catalogue.")
    position: Point
    rotation: float = Field(default=0, description="Degrees, clockwise in plan view. 0 faces down the page.")
    size: tuple[float, float, float] | None = Field(default=None, description="Optional width, depth, height.")
    variant: str | None = Field(default=None, max_length=32)


class Room(_Model):
    id: Id
    name: str = Field(min_length=1, max_length=80)
    type: RoomType = RoomType.OTHER
    polygon: list[Point] = Field(min_length=3, max_length=256)
    floor: FloorFinish | None = Field(default=None, description="Defaults by room type.")
    ceiling: bool = True
    furnish: bool = Field(default=True, description="Let the builder place furniture when none is listed.")
    furniture: list[FurnitureItem] | None = None


class Column(_Model):
    id: Id
    center: Point
    size: tuple[Length, Length]
    height: float | None = Field(default=None, gt=0)


class StairFlight(_Model):
    """A straight run of steps (or a landing when ``z_start == z_end``).

    The flight runs along the centre line from ``start`` to ``end``. Heights are
    relative to the level's floor; use negative values for a stair that goes
    down to the level below.
    """

    id: Id
    start: Point
    end: Point
    width: Length
    z_start: float
    z_end: float
    steps: int | None = Field(default=None, ge=1, le=64)


class Level(_Model):
    id: Id
    name: str = Field(min_length=1, max_length=80)
    elevation: float = Field(default=0, description="Finished floor level above the site datum.")
    height: float | None = Field(default=None, gt=0, description="Floor to ceiling. Defaults to 3 m / 10 ft.")
    slab: float | None = Field(default=None, gt=0, description="Slab thickness. Defaults to 0.15 m / 0.5 ft.")
    walls: list[Wall] = Field(default_factory=list)
    rooms: list[Room] = Field(default_factory=list)
    columns: list[Column] = Field(default_factory=list)
    stairs: list[StairFlight] = Field(default_factory=list)


class Style(_Model):
    preset: StylePreset = StylePreset.WARM_MODERN
    wall_interior: Hex | None = None
    wall_exterior: Hex | None = None
    accent: Hex | None = None
    trim: Hex | None = None


class Site(_Model):
    ground: bool = Field(default=True, description="Draw a ground plane around the building.")
    ground_finish: Literal["grass", "paving", "none"] = "grass"
    margin: float = Field(default=6, ge=0, description="Ground extends this far past the building.")
    boundary: Literal["wall", "none"] = Field(
        default="wall",
        description="A compound wall at the plot edge (the ground's outer edge), with a gate opposite each "
        "outside door and shrubs along its inside. Skipped when the margin is under 1.5 m.",
    )
    boundary_height: float = Field(default=1.5, ge=0.6, le=3.0, description="Height of the compound wall.")


class Plan(_Model):
    schema_version: Literal["1.0"] = SCHEMA_VERSION
    name: str = Field(min_length=1, max_length=120)
    units: Units = Units.FEET
    levels: list[Level] = Field(min_length=1, max_length=12)
    style: Style = Field(default_factory=Style)
    site: Site = Field(default_factory=Site)
    meta: dict[str, Any] = Field(
        default_factory=dict,
        description="Free-form data for tools (editor underlay, source file). Ignored by the builder.",
    )

    @field_validator("levels")
    @classmethod
    def _unique_level_ids(cls, levels: list[Level]) -> list[Level]:
        ids = [lv.id for lv in levels]
        if len(ids) != len(set(ids)):
            raise ValueError("level ids must be unique")
        return levels

    @model_validator(mode="after")
    def _unique_element_ids(self) -> Plan:
        seen: set[str] = set()
        for lv in self.levels:
            for el_id in _element_ids(lv):
                if el_id in seen:
                    raise ValueError(f"duplicate element id {el_id!r}; ids must be unique across the plan")
                seen.add(el_id)
        return self

    def level(self, level_id: str) -> Level:
        for lv in self.levels:
            if lv.id == level_id:
                return lv
        raise KeyError(level_id)


def _element_ids(lv: Level) -> list[str]:
    out: list[str] = []
    for w in lv.walls:
        out.append(w.id)
        out.extend(o.id for o in w.openings)
    out.extend(r.id for r in lv.rooms)
    out.extend(c.id for c in lv.columns)
    out.extend(s.id for s in lv.stairs)
    return out
