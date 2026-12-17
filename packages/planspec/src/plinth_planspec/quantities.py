"""A quantity takeoff and a priced estimate (bill of quantities) from a plan.

Everything here is plain geometry on the resolved plan, so the same plan always
gives the same numbers. Quantities are measured the simple way a site engineer
would on a first pass:

- floors and ceilings from room polygons,
- walls on centre lines, so each junction is counted once per wall,
- paint per face, net of door and window openings,
- masonry as centre-line length x height x thickness, net of openings,
- skirting on room perimeters (gross, before door gaps),
- bathroom wall tiles up to a fixed dado height.

The rates are a starting point, not a quote. A firm sets its own rate card and
every amount follows from it.
"""

from __future__ import annotations

import csv
import io
from typing import Any

from pydantic import BaseModel, Field

from . import geometry as g
from .models import FloorFinish, OpeningType, Plan, RoomType, WallKind
from .units import resolve

WET_ROOMS = {RoomType.BATHROOM, RoomType.TOILET}
OPEN_ROOMS = {RoomType.TERRACE}  # no ceiling
NO_SKIRTING = WET_ROOMS | {RoomType.BALCONY, RoomType.TERRACE, RoomType.PARKING}
DADO_HEIGHT = 2.1  # m, wall tiles in bathrooms


class RateCard(BaseModel):
    """Unit rates in one currency. Areas are per m², lengths per m, volumes per m³."""

    currency: str = Field(default="INR", min_length=3, max_length=3)
    floor: dict[str, float] = Field(
        default_factory=lambda: {
            FloorFinish.MARBLE.value: 2400.0,
            FloorFinish.WOOD.value: 3200,
            FloorFinish.TILE.value: 1200,
            FloorFinish.BATH_TILE.value: 1400,
            FloorFinish.STONE.value: 1800,
            FloorFinish.OUTDOOR.value: 950,
            FloorFinish.CONCRETE.value: 450,
            FloorFinish.CARPET.value: 1600,
        }
    )
    interior_paint: float = Field(default=38, ge=0)
    exterior_paint: float = Field(default=60, ge=0)
    ceiling_paint: float = Field(default=42, ge=0)
    wall_tile: float = Field(default=1300, ge=0)
    skirting: float = Field(default=280, ge=0)
    masonry: float = Field(default=6800, ge=0)
    door: float = Field(default=18000, ge=0, description="Per hinged door, with frame and hardware.")
    sliding_door: float = Field(default=34000, ge=0, description="Per sliding door.")
    window: float = Field(default=7800, ge=0, description="Per m² of window, glazed and fixed.")
    contingency_pct: float = Field(default=5, ge=0, le=50)
    tax_pct: float = Field(default=18, ge=0, le=50)


DEFAULT_RATES = RateCard()


class Line(BaseModel):
    code: str
    item: str
    level: str | None
    qty: float
    unit: str
    rate: float
    amount: float


def _r(x: float, nd: int = 2) -> float:
    return round(x + 0.0, nd)


def _opening_area(o: Any) -> float:
    return float(o.width) * max(0.0, float(o.head) - float(o.sill))


def takeoff(plan: Plan) -> list[dict[str, Any]]:
    """Raw quantities per level, before any rates."""
    rp = resolve(plan)
    out = []
    for lv in rp.levels:
        floors: dict[str, float] = {}
        ceiling = skirting = wet_perimeter = 0.0
        for r in lv.rooms:
            a = g.area(r.polygon)
            key = (r.floor or FloorFinish.TILE).value
            floors[key] = floors.get(key, 0.0) + a
            if r.type not in OPEN_ROOMS:
                ceiling += a
            per = sum(g.dist(p, q) for p, q in zip(r.polygon, r.polygon[1:] + r.polygon[:1], strict=True))
            if r.type in WET_ROOMS:
                wet_perimeter += per
            elif r.type not in NO_SKIRTING:
                skirting += per
        paint_in = paint_out = masonry = window_m2 = 0.0
        doors = sliding = windows = 0
        for w in lv.walls:
            length = g.dist(w.start, w.end)
            h = float(w.height or lv.height or 0)
            face = length * h
            gaps = 0.0
            for o in w.openings:
                gaps += _opening_area(o)
                if o.type == OpeningType.DOOR:
                    doors += 1
                elif o.type == OpeningType.SLIDING_DOOR:
                    sliding += 1
                elif o.type == OpeningType.WINDOW:
                    windows += 1
                    window_m2 += _opening_area(o)
            net = max(0.0, face - gaps)
            masonry += net * float(w.thickness)
            if w.kind == WallKind.EXTERIOR:
                paint_in += net
                paint_out += net
            elif w.kind == WallKind.PARAPET:
                paint_out += 2 * net
            else:
                paint_in += 2 * net
        tiles = wet_perimeter * min(DADO_HEIGHT, float(lv.height or DADO_HEIGHT))
        # tiled faces are not painted (approximate: take them off the inside paint)
        paint_in = max(0.0, paint_in - tiles)
        out.append(
            {
                "id": lv.id,
                "name": lv.name,
                "floors_m2": {k: _r(v) for k, v in sorted(floors.items())},
                "ceiling_m2": _r(ceiling),
                "interior_paint_m2": _r(paint_in),
                "exterior_paint_m2": _r(paint_out),
                "wall_tile_m2": _r(tiles),
                "skirting_m": _r(skirting),
                "masonry_m3": _r(masonry, 3),
                "doors": doors,
                "sliding_doors": sliding,
                "windows": windows,
                "window_m2": _r(window_m2),
            }
        )
    return out


FLOOR_NAMES = {
    "marble": "Marble flooring",
    "wood": "Wood flooring",
    "tile": "Vitrified tile flooring",
    "bath_tile": "Anti-skid tile flooring",
    "stone": "Stone flooring",
    "outdoor": "Outdoor paving",
    "concrete": "Concrete floor finish",
    "carpet": "Carpet",
}


def estimate(plan: Plan, rates: RateCard | None = None) -> dict[str, Any]:
    """A priced bill of quantities. Deterministic for a given plan and rate card."""
    rc = rates or DEFAULT_RATES
    lines: list[Line] = []

    def add(code: str, item: str, level: str, qty: float, unit: str, rate: float) -> None:
        if qty <= 0:
            return
        lines.append(Line(code=code, item=item, level=level, qty=qty, unit=unit, rate=rate, amount=_r(qty * rate)))

    for lv in takeoff(plan):
        name = lv["name"]
        for fin, a in lv["floors_m2"].items():
            add(f"FL-{fin}", FLOOR_NAMES.get(fin, fin), name, a, "m²", rc.floor.get(fin, 0.0))
        add("SK", "Skirting", name, lv["skirting_m"], "m", rc.skirting)
        add("WT", "Bathroom wall tiles", name, lv["wall_tile_m2"], "m²", rc.wall_tile)
        add("PT-in", "Interior wall paint", name, lv["interior_paint_m2"], "m²", rc.interior_paint)
        add("PT-out", "Exterior wall paint", name, lv["exterior_paint_m2"], "m²", rc.exterior_paint)
        add("PT-ceil", "Ceiling paint", name, lv["ceiling_m2"], "m²", rc.ceiling_paint)
        add("MS", "Walls (block masonry)", name, lv["masonry_m3"], "m³", rc.masonry)
        add("DR", "Doors", name, lv["doors"], "no.", rc.door)
        add("DR-sl", "Sliding doors", name, lv["sliding_doors"], "no.", rc.sliding_door)
        add("WN", "Windows", name, lv["window_m2"], "m²", rc.window)

    subtotal = _r(sum(ln.amount for ln in lines))
    contingency = _r(subtotal * rc.contingency_pct / 100)
    tax = _r((subtotal + contingency) * rc.tax_pct / 100)
    return {
        "name": plan.name,
        "currency": rc.currency,
        "rates": rc.model_dump(),
        "lines": [ln.model_dump() for ln in lines],
        "subtotal": subtotal,
        "contingency_pct": rc.contingency_pct,
        "contingency": contingency,
        "tax_pct": rc.tax_pct,
        "tax": tax,
        "total": _r(subtotal + contingency + tax),
        "note": "Finishes, walls and openings only. Measured from the plan on centre lines; "
        "excludes structure, services, furniture and labour not built into the rates.",
    }


def estimate_csv(est: dict[str, Any]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    cur = est["currency"]
    w.writerow(["Code", "Item", "Level", "Qty", "Unit", f"Rate ({cur})", f"Amount ({cur})"])
    for ln in est["lines"]:
        w.writerow([ln["code"], ln["item"], ln["level"], ln["qty"], ln["unit"], ln["rate"], ln["amount"]])
    w.writerow([])
    w.writerow(["", "Subtotal", "", "", "", "", est["subtotal"]])
    w.writerow(["", f"Contingency {est['contingency_pct']:g}%", "", "", "", "", est["contingency"]])
    w.writerow(["", f"Tax {est['tax_pct']:g}%", "", "", "", "", est["tax"]])
    w.writerow(["", "Total", "", "", "", "", est["total"]])
    return buf.getvalue()
