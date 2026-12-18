"""What lies around the house: the compound wall at the plot edge and the hedge along it.

Seen through a window, an empty ground plane running to the horizon is what gives a
render away. A plastered boundary wall with a gate opposite the entrance, and a clipped
hedge inside it, is what a typical plot actually looks like.

Everything here is in plan coordinates (metres, y down the page) and deterministic.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from plinth_planspec import Plan
from plinth_planspec.models import OpeningType, WallKind

from .mesh import MeshBatch

THICK = 0.2  # boundary wall thickness
GATE = 3.6  # gate opening, wide enough for a car
HEDGE_DEPTH = 0.6
HEDGE_HEIGHT = 1.0  # runs vary by 10% either way
HEDGE_RUN = 2.4  # metres per run along the wall
HEDGE_END = 0.3  # keep runs off the piers at corners and gates
HEDGE_CLEAR = 0.9  # keep runs this far from the house
ROUNDING = {"hedge": 0.16}  # clipped hedges have soft shoulders
MIN_MARGIN = 1.5  # below this the plot is too tight for a wall and a hedge


@dataclass(frozen=True)
class Edge:
    """One side of the plot: from ``a`` to ``b`` (plan coords), inner normal ``n``."""

    a: tuple[float, float]
    b: tuple[float, float]
    n: tuple[float, float]

    @property
    def length(self) -> float:
        return math.dist(self.a, self.b)

    def at(self, t: float, inset: float = 0.0) -> tuple[float, float]:
        return (
            self.a[0] + (self.b[0] - self.a[0]) * t / self.length + self.n[0] * inset,
            self.a[1] + (self.b[1] - self.a[1]) * t / self.length + self.n[1] * inset,
        )


def plot_edges(house: list[float], margin: float) -> list[Edge]:
    """The four sides of the plot, ``margin`` out from the house's plan bounds."""
    x0, y0, x1, y1 = house[0] - margin, house[1] - margin, house[2] + margin, house[3] + margin
    return [
        Edge((x0, y0), (x1, y0), (0.0, 1.0)),  # top
        Edge((x1, y0), (x1, y1), (-1.0, 0.0)),  # right
        Edge((x1, y1), (x0, y1), (0.0, -1.0)),  # bottom
        Edge((x0, y1), (x0, y0), (1.0, 0.0)),  # left
    ]


def gates(rp: Plan, house: list[float], edges: list[Edge]) -> dict[int, list[tuple[float, float]]]:
    """Gaps in the wall, as (start, end) distances along each edge: one opposite every outside door."""
    lowest = min(rp.levels, key=lambda v: v.elevation)
    out: dict[int, list[tuple[float, float]]] = {}
    for w in lowest.walls:
        if w.kind != WallKind.EXTERIOR:
            continue
        length = math.dist(w.start, w.end)
        if length <= 0:
            continue
        for o in w.openings:
            if o.type not in (OpeningType.DOOR, OpeningType.SLIDING_DOOR):
                continue
            t = (o.offset + o.width / 2) / length
            cx = w.start[0] + (w.end[0] - w.start[0]) * t
            cy = w.start[1] + (w.end[1] - w.start[1]) * t
            # the plot side the door faces: the house edge it is nearest to
            dist = [cy - house[1], house[2] - cx, house[3] - cy, cx - house[0]]
            i = min(range(4), key=lambda k: dist[k])
            e = edges[i]
            along = abs(cx - e.a[0]) if i in (0, 2) else abs(cy - e.a[1])
            lo, hi = max(0.0, along - GATE / 2), min(e.length, along + GATE / 2)
            out.setdefault(i, []).append((lo, hi))
    return {i: _merge(spans) for i, spans in out.items()}


def _merge(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    merged: list[tuple[float, float]] = []
    for lo, hi in sorted(spans):
        if merged and lo <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return merged


def _solid(length: float, gaps: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out, t = [], 0.0
    for lo, hi in gaps:
        if lo > t:
            out.append((t, lo))
        t = max(t, hi)
    if t < length:
        out.append((t, length))
    return [s for s in out if s[1] - s[0] > 0.05]


def boundary_wall(
    batch: MeshBatch, edges: list[Edge], gaps: dict[int, list[tuple[float, float]]], z0: float, height: float
) -> None:
    """Plastered wall with a stone coping and square piers at the corners and gate posts."""
    for i, e in enumerate(edges):
        for lo, hi in _solid(e.length, gaps.get(i, [])):
            (ax, ay), (bx, by) = e.at(lo), e.at(hi)
            # the wall sits just inside the plot line; corners overlap by THICK so they close
            nx, ny = e.n
            xa, xb = sorted((ax, bx))
            ya, yb = sorted((ay, by))
            if nx == 0:  # runs along x
                y = ay + ny * THICK / 2
                box = (xa, xb, y - THICK / 2, y + THICK / 2)
                cap = (xa - 0.03, xb + 0.03, y - THICK / 2 - 0.03, y + THICK / 2 + 0.03)
            else:
                x = ax + nx * THICK / 2
                box = (x - THICK / 2, x + THICK / 2, ya, yb)
                cap = (x - THICK / 2 - 0.03, x + THICK / 2 + 0.03, ya - 0.03, yb + 0.03)
            batch.abox(*box, z0, z0 + height, "wall_ext")
            batch.abox(*cap, z0 + height, z0 + height + 0.06, "coping")
            for t in (lo, hi):
                px, py = e.at(t, THICK / 2)
                p = 0.19
                batch.abox(px - p, px + p, py - p, py + p, z0, z0 + height + 0.12, "wall_ext")
                batch.abox(px - p - 0.03, px + p + 0.03, py - p - 0.03, py + p + 0.03, z0 + height + 0.12,
                           z0 + height + 0.18, "coping")  # fmt: skip


def hedges(
    batch: MeshBatch,
    edges: list[Edge],
    gaps: dict[int, list[tuple[float, float]]],
    house: list[float],
    z0: float,
) -> None:
    """Clipped hedges along the inside of the wall, in short runs of slightly different heights.

    The run heights come from where each run starts, so a plan always gets the same garden.
    Runs that would come within ``HEDGE_CLEAR`` of the house are left out.
    """
    hx0, hy0 = house[0] - HEDGE_CLEAR, house[1] - HEDGE_CLEAR
    hx1, hy1 = house[2] + HEDGE_CLEAR, house[3] + HEDGE_CLEAR
    for i, e in enumerate(edges):
        for lo, hi in _solid(e.length, gaps.get(i, [])):
            lo, hi = lo + HEDGE_END, hi - HEDGE_END
            if hi - lo < 1.0:
                continue
            n = max(1, round((hi - lo) / HEDGE_RUN))
            step = (hi - lo) / n
            for k in range(n):
                t0, t1 = lo + step * k, lo + step * (k + 1)
                (ax, ay), (bx, by) = e.at(t0, THICK + 0.02), e.at(t1, THICK + 0.02 + HEDGE_DEPTH)
                x0, x1 = sorted((ax, bx))
                y0, y1 = sorted((ay, by))
                if x0 < hx1 and x1 > hx0 and y0 < hy1 and y1 > hy0:
                    continue
                h = HEDGE_HEIGHT * (0.9 + 0.2 * _hash(x0 + x1, y0 + y1))
                batch.abox(x0, x1, y0, y1, z0, z0 + h, "hedge")


def _hash(x: float, y: float) -> float:
    """A stable number in [0, 1) from a position."""
    return (math.sin(x * 12.9898 + y * 78.233) * 43758.5453) % 1.0
