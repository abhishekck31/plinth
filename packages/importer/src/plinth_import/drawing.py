"""The neutral form every reader produces: lines, arcs and text, in metres.

Coordinates are y-up, as both DXF and PDF store them; the recogniser flips
them to the plan's y-down at the end.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Seg:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def length(self) -> float:
        return math.hypot(self.x1 - self.x0, self.y1 - self.y0)

    def scaled(self, k: float) -> Seg:
        return Seg(self.x0 * k, self.y0 * k, self.x1 * k, self.y1 * k)


@dataclass(frozen=True)
class Arc:
    """A circular arc; angles in degrees, counter-clockwise from +x."""

    cx: float
    cy: float
    r: float
    start: float
    end: float

    def scaled(self, k: float) -> Arc:
        return Arc(self.cx * k, self.cy * k, self.r * k, self.start, self.end)

    def mid(self) -> tuple[float, float]:
        sweep = (self.end - self.start) % 360
        a = math.radians(self.start + sweep / 2)
        return self.cx + self.r * math.cos(a), self.cy + self.r * math.sin(a)

    def ends(self) -> tuple[tuple[float, float], tuple[float, float]]:
        a, b = math.radians(self.start), math.radians(self.end)
        return (
            (self.cx + self.r * math.cos(a), self.cy + self.r * math.sin(a)),
            (self.cx + self.r * math.cos(b), self.cy + self.r * math.sin(b)),
        )


@dataclass(frozen=True)
class Label:
    x: float
    y: float
    text: str
    height: float = 0.0

    def scaled(self, k: float) -> Label:
        return Label(self.x * k, self.y * k, self.text, self.height * k)


@dataclass
class Drawing:
    segs: list[Seg] = field(default_factory=list)
    arcs: list[Arc] = field(default_factory=list)
    labels: list[Label] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def scaled(self, k: float) -> Drawing:
        return Drawing(
            [s.scaled(k) for s in self.segs],
            [a.scaled(k) for a in self.arcs],
            [lb.scaled(k) for lb in self.labels],
            list(self.warnings),
        )


def arc_from_points(pts: list[tuple[float, float]]) -> Arc | None:
    """Fit a circle through the first, middle and last of a curve's points (PDF door swings)."""
    if len(pts) < 3:
        return None
    (ax, ay), (bx, by), (cx, cy) = pts[0], pts[len(pts) // 2], pts[-1]
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9:
        return None
    ux = ((ax**2 + ay**2) * (by - cy) + (bx**2 + by**2) * (cy - ay) + (cx**2 + cy**2) * (ay - by)) / d
    uy = ((ax**2 + ay**2) * (cx - bx) + (bx**2 + by**2) * (ax - cx) + (cx**2 + cy**2) * (bx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    a0 = math.degrees(math.atan2(ay - uy, ax - ux))
    a1 = math.degrees(math.atan2(cy - uy, cx - ux))
    am = math.degrees(math.atan2(by - uy, bx - ux))
    # orient counter-clockwise so the middle point lies inside the sweep
    if (am - a0) % 360 > (a1 - a0) % 360:
        a0, a1 = a1, a0
    return Arc(ux, uy, r, a0 % 360, a1 % 360)
