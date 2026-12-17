"""Unit conversion and default resolution.

``resolve()`` returns a copy of a plan in metres with every optional value
filled in, so downstream code (builder, summaries, SVG) never has to think about
units or defaults.
"""

from __future__ import annotations

from .models import (
    FloorFinish,
    Opening,
    OpeningType,
    Plan,
    Point,
    RoomType,
    Units,
)

FT = 0.3048

# Defaults in metres.
DEFAULT_LEVEL_HEIGHT = 3.0
DEFAULT_SLAB = 0.15
DOOR_HEAD = 2.13
WINDOW_SILL = 0.9
WINDOW_HEAD = 2.13
PARAPET_HEIGHT = 1.0

DEFAULT_FLOOR: dict[RoomType, FloorFinish] = {
    RoomType.LIVING: FloorFinish.MARBLE,
    RoomType.DINING: FloorFinish.MARBLE,
    RoomType.KITCHEN: FloorFinish.TILE,
    RoomType.BEDROOM: FloorFinish.WOOD,
    RoomType.MASTER_BEDROOM: FloorFinish.WOOD,
    RoomType.KIDS_BEDROOM: FloorFinish.WOOD,
    RoomType.BATHROOM: FloorFinish.BATH_TILE,
    RoomType.TOILET: FloorFinish.BATH_TILE,
    RoomType.STUDY: FloorFinish.WOOD,
    RoomType.BALCONY: FloorFinish.OUTDOOR,
    RoomType.UTILITY: FloorFinish.TILE,
    RoomType.FOYER: FloorFinish.MARBLE,
    RoomType.CORRIDOR: FloorFinish.MARBLE,
    RoomType.POOJA: FloorFinish.MARBLE,
    RoomType.STORE: FloorFinish.TILE,
    RoomType.STAIRCASE: FloorFinish.STONE,
    RoomType.PARKING: FloorFinish.CONCRETE,
    RoomType.TERRACE: FloorFinish.OUTDOOR,
    RoomType.OTHER: FloorFinish.TILE,
}


def scale_for(units: Units | str) -> float:
    """Metres per plan unit."""
    return FT if Units(units) == Units.FEET else 1.0


def to_display(value_m: float, units: Units | str) -> float:
    return value_m / scale_for(units)


def _pt(p: Point, k: float) -> Point:
    return (p[0] * k, p[1] * k)


def _opening_defaults(o: Opening, k: float, wall_h: float) -> Opening:
    sill = o.sill * k if o.sill is not None else None
    head = o.head * k if o.head is not None else None
    if o.type in (OpeningType.DOOR, OpeningType.SLIDING_DOOR, OpeningType.OPENING):
        sill = 0.0 if sill is None else sill
        head = min(DOOR_HEAD, wall_h) if head is None else head
    else:
        sill = WINDOW_SILL if sill is None else sill
        head = min(WINDOW_HEAD, wall_h) if head is None else head
    return o.model_copy(update={"offset": o.offset * k, "width": o.width * k, "sill": sill, "head": head})


def resolve(plan: Plan) -> Plan:
    """Return the plan in metres with all defaults filled in."""
    k = scale_for(plan.units)
    levels = []
    for lv in plan.levels:
        height = lv.height * k if lv.height is not None else DEFAULT_LEVEL_HEIGHT
        slab = lv.slab * k if lv.slab is not None else DEFAULT_SLAB
        walls = []
        for w in lv.walls:
            if w.height is not None:
                wh = w.height * k
            elif w.kind == "parapet":
                wh = PARAPET_HEIGHT
            else:
                wh = height
            walls.append(
                w.model_copy(
                    update={
                        "start": _pt(w.start, k),
                        "end": _pt(w.end, k),
                        "thickness": w.thickness * k,
                        "height": wh,
                        "base": w.base * k,
                        "openings": [_opening_defaults(o, k, wh) for o in w.openings],
                    }
                )
            )
        rooms = []
        for r in lv.rooms:
            furniture = None
            if r.furniture is not None:
                furniture = [
                    f.model_copy(
                        update={
                            "position": _pt(f.position, k),
                            "size": tuple(v * k for v in f.size) if f.size else None,
                        }
                    )
                    for f in r.furniture
                ]
            rooms.append(
                r.model_copy(
                    update={
                        "polygon": [_pt(p, k) for p in r.polygon],
                        "floor": r.floor or DEFAULT_FLOOR[r.type],
                        "furniture": furniture,
                    }
                )
            )
        columns = [
            c.model_copy(
                update={
                    "center": _pt(c.center, k),
                    "size": (c.size[0] * k, c.size[1] * k),
                    "height": c.height * k if c.height is not None else height,
                }
            )
            for c in lv.columns
        ]
        stairs = [
            s.model_copy(
                update={
                    "start": _pt(s.start, k),
                    "end": _pt(s.end, k),
                    "width": s.width * k,
                    "z_start": s.z_start * k,
                    "z_end": s.z_end * k,
                }
            )
            for s in lv.stairs
        ]
        levels.append(
            lv.model_copy(
                update={
                    "elevation": lv.elevation * k,
                    "height": height,
                    "slab": slab,
                    "walls": walls,
                    "rooms": rooms,
                    "columns": columns,
                    "stairs": stairs,
                }
            )
        )
    site = plan.site.model_copy(update={"margin": plan.site.margin * k})
    return plan.model_copy(update={"units": Units.METRES, "levels": levels, "site": site})
