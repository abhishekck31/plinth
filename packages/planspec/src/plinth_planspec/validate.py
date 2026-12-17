"""Checks that go beyond the schema: geometry that would build badly or not at all.

Errors stop a build. Warnings are shown to the user but the model still builds.
"""

from __future__ import annotations

import itertools
from dataclasses import asdict, dataclass
from typing import Any, Literal

from pydantic import ValidationError

from . import geometry as g
from .models import OpeningType, Plan
from .units import resolve

Severity = Literal["error", "warning"]

MIN_WALL = 0.05  # metres
MIN_ROOM_AREA = 0.5  # square metres
MAX_DOOR_WIDTH = 3.0
MAX_ELEMENTS = 5_000


@dataclass(frozen=True)
class Issue:
    severity: Severity
    code: str
    message: str
    path: str
    element_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Report:
    issues: list[Issue]

    @property
    def ok(self) -> bool:
        return not any(i.severity == "error" for i in self.issues)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "warning"]

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "issues": [i.to_dict() for i in self.issues]}


def validate_data(data: Any) -> tuple[Plan | None, Report]:
    """Parse untrusted JSON-like data and run every check."""
    try:
        plan = Plan.model_validate(data)
    except ValidationError as exc:
        issues = [
            Issue(
                "error",
                "schema",
                err["msg"],
                ".".join(str(p) for p in err["loc"]) or "$",
            )
            for err in exc.errors(include_url=False)
        ]
        return None, Report(issues)
    return plan, validate(plan)


def validate(plan: Plan) -> Report:
    issues: list[Issue] = []
    rp = resolve(plan)
    count = 0
    for li, lv in enumerate(rp.levels):
        base = f"levels.{li}"
        count += len(lv.walls) + len(lv.rooms) + len(lv.columns) + len(lv.stairs)
        count += sum(len(w.openings) for w in lv.walls)
        for wi, w in enumerate(lv.walls):
            wp = f"{base}.walls.{wi}"
            length = g.wall_length(w)
            if length < MIN_WALL:
                issues.append(Issue("error", "wall_too_short", f"Wall {w.id} has no length.", wp, w.id))
                continue
            assert w.height is not None
            spans: list[tuple[float, float, str]] = []
            for oi, o in enumerate(w.openings):
                op = f"{wp}.openings.{oi}"
                assert o.sill is not None and o.head is not None
                if o.offset + o.width > length + 1e-3:
                    issues.append(
                        Issue(
                            "error",
                            "opening_outside_wall",
                            f"{o.type.value.replace('_', ' ').capitalize()} {o.id} runs past the end of wall {w.id}.",
                            op,
                            o.id,
                        )
                    )
                if o.head <= o.sill:
                    issues.append(
                        Issue(
                            "error", "opening_head_below_sill", f"Opening {o.id} has its head below its sill.", op, o.id
                        )
                    )
                if o.head > w.height + 1e-3:
                    issues.append(
                        Issue(
                            "error", "opening_taller_than_wall", f"Opening {o.id} is taller than wall {w.id}.", op, o.id
                        )
                    )
                if o.type in (OpeningType.DOOR,) and o.width / o.leaves > MAX_DOOR_WIDTH / 2 + 0.3:
                    issues.append(
                        Issue(
                            "warning",
                            "wide_door_leaf",
                            f"Door {o.id} has a very wide leaf; consider two leaves.",
                            op,
                            o.id,
                        )
                    )
                if o.type == OpeningType.WINDOW and o.sill == 0:
                    issues.append(
                        Issue(
                            "warning",
                            "window_at_floor",
                            f"Window {o.id} starts at the floor; use a sliding door instead?",
                            op,
                            o.id,
                        )
                    )
                spans.append((o.offset, o.offset + o.width, o.id))
            spans.sort()
            for (_a0, a1, aid), (b0, _b1, bid) in itertools.pairwise(spans):
                if b0 < a1 - 1e-3:
                    issues.append(
                        Issue("error", "openings_overlap", f"Openings {aid} and {bid} overlap on wall {w.id}.", wp, bid)
                    )
        for ri, r in enumerate(lv.rooms):
            rp_ = f"{base}.rooms.{ri}"
            if not g.is_simple(r.polygon):
                issues.append(Issue("error", "room_self_intersects", f"Room {r.name} crosses over itself.", rp_, r.id))
                continue
            a = g.area(r.polygon)
            if a < MIN_ROOM_AREA:
                issues.append(Issue("warning", "room_tiny", f"Room {r.name} is very small ({a:.2f} m²).", rp_, r.id))
        for ri, r in enumerate(lv.rooms):
            for rj in range(ri + 1, len(lv.rooms)):
                other = lv.rooms[rj]
                if _polys_overlap(r.polygon, other.polygon):
                    issues.append(
                        Issue(
                            "warning",
                            "rooms_overlap",
                            f"Rooms {r.name} and {other.name} overlap.",
                            f"{base}.rooms.{rj}",
                            other.id,
                        )
                    )
        if not lv.walls and not lv.rooms:
            issues.append(Issue("warning", "level_empty", f"Level {lv.name} has nothing on it yet.", base, lv.id))
    if count > MAX_ELEMENTS:
        issues.append(
            Issue("error", "plan_too_large", f"The plan has {count} elements; the limit is {MAX_ELEMENTS}.", "$")
        )
    return Report(issues)


def _polys_overlap(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> bool:
    """Cheap overlap test: an interior sample point of one polygon inside the other.

    Shared edges (rooms that touch along a wall) do not count as overlapping.
    """
    ax0, ay0, ax1, ay1 = g.bbox(a)
    bx0, by0, bx1, by1 = g.bbox(b)
    if ax1 <= bx0 or bx1 <= ax0 or ay1 <= by0 or by1 <= ay0:
        return False
    pa = g.polygon_label_point(a)
    pb = g.polygon_label_point(b)
    return g.point_in_polygon(pa, b) or g.point_in_polygon(pb, a)
