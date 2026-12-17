"""Human-readable facts about a plan: areas, counts, extents."""

from __future__ import annotations

from typing import Any

from . import geometry as g
from .models import OpeningType, Plan
from .units import resolve, scale_for

SQFT_PER_SQM = 10.7639


def summarize(plan: Plan) -> dict[str, Any]:
    rp = resolve(plan)
    k = scale_for(plan.units)
    levels = []
    total_m2 = 0.0
    for lv in rp.levels:
        rooms: list[dict[str, Any]] = []
        for r in lv.rooms:
            a = g.area(r.polygon)
            total_m2 += a
            label = g.polygon_label_point(r.polygon)
            rooms.append(
                {
                    "id": r.id,
                    "name": r.name,
                    "type": r.type.value,
                    "area_m2": round(a, 2),
                    "area_sqft": round(a * SQFT_PER_SQM, 1),
                    "label_point": [round(label[0] / k, 3), round(label[1] / k, 3)],
                }
            )
        doors = sum(1 for w in lv.walls for o in w.openings if o.type in (OpeningType.DOOR, OpeningType.SLIDING_DOOR))
        windows = sum(1 for w in lv.walls for o in w.openings if o.type == OpeningType.WINDOW)
        pts = [p for w in lv.walls for p in (w.start, w.end)] + [p for r in lv.rooms for p in r.polygon]
        extent = None
        if pts:
            x0, y0, x1, y1 = g.bbox(pts)
            extent = {"width_m": round(x1 - x0, 2), "depth_m": round(y1 - y0, 2)}
        levels.append(
            {
                "id": lv.id,
                "name": lv.name,
                "rooms": rooms,
                "walls": len(lv.walls),
                "doors": doors,
                "windows": windows,
                "extent": extent,
                "room_area_m2": round(sum(r["area_m2"] for r in rooms), 2),
            }
        )
    return {
        "name": plan.name,
        "units": plan.units.value,
        "levels": levels,
        "room_area_m2": round(total_m2, 2),
        "room_area_sqft": round(total_m2 * SQFT_PER_SQM, 1),
    }
