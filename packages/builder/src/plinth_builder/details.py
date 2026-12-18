"""The small things every real room has: skirting, curtains, switches, downlights.

None of these are in a floor plan, and none change the layout, but a room
without them reads as a model. They are drawn from the walls, openings and
rooms the plan already has, so every plan gets them the same way:

* skirting boards along every indoor wall face, stopped at door openings;
* pleated curtains on a rod either side of each window and sliding door;
* a light switch beside each door, on the room side, at the latch edge;
* recessed downlights on an even grid in every indoor room with a ceiling.

All geometry is plan metres relative to the level floor, like ``architecture``.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence

from plinth_planspec import geometry as g
from plinth_planspec.models import Level, OpeningType, Room, RoomType, Wall, WallKind

from .mesh import Frame, MeshBatch, to_blender

SKIRT_H = 0.09
SKIRT_D = 0.012
CURTAIN_GAP = 0.1  # from the wall face to the curtain
DOWNLIGHT_GRID = 1.6  # metres between downlights
DOWNLIGHT_R = 0.045
TRIM_R = 0.06

Point = tuple[float, float]


def _indoor_side(w: Wall, rooms: Sequence[Room], outdoor: Collection[RoomType], s: float, side: int) -> Room | None:
    """The indoor room just off one face of a wall (``side`` 1 = left of its direction)."""
    n = g.left_normal(g.wall_dir(w))
    p = g.add(g.point_on_wall(w, s), g.mul(n, side * (w.thickness / 2 + 0.25)))
    for r in rooms:
        if r.type not in outdoor and g.point_in_polygon(p, r.polygon):
            return r
    return None


def build_details(level: Level, outdoor: Collection[RoomType], height: float, batch: MeshBatch) -> None:
    """Draw skirting, curtains and switches for a level."""
    for w in level.walls:
        if w.kind == WallKind.PARAPET or w.base > 0.05:
            continue
        length = g.wall_length(w)
        if length < 0.2:
            continue
        fr = Frame(w.start, g.wall_dir(w))
        t = w.thickness / 2
        for side in (1, -1):
            if _indoor_side(w, level.rooms, outdoor, length / 2, side) is None:
                continue
            _skirting(w, fr, t, length, side, batch)
            for o in w.openings:
                if o.type in (OpeningType.WINDOW, OpeningType.SLIDING_DOOR):
                    _curtains(
                        fr, t, o.offset, o.offset + o.width, o.head or 2.1, min(height, w.height or height), side, batch
                    )
                elif o.type == OpeningType.DOOR:
                    _switch(fr, t, o.offset, o.offset + o.width, o.hinge, side, length, batch)


def _skirting(w: Wall, fr: Frame, t: float, length: float, side: int, batch: MeshBatch) -> None:
    cuts = sorted(
        (o.offset - 0.07, o.offset + o.width + 0.07)  # stop at the architrave
        for o in w.openings
        if o.type != OpeningType.WINDOW and (o.sill or 0.0) < 0.05
    )
    spans: list[tuple[float, float]] = []
    s = t
    for c0, c1 in cuts:
        if c0 > s:
            spans.append((s, c0))
        s = max(s, c1)
    if length - t > s:
        spans.append((s, length - t))
    b0, b1 = sorted((side * t, side * (t + SKIRT_D)))
    for a0, a1 in spans:
        if a1 - a0 > 0.05:
            batch.box(fr, a0, a1, b0, b1, 0.0, SKIRT_H, "skirting")


def _curtains(
    fr: Frame, t: float, a0: float, a1: float, head: float, height: float, side: int, batch: MeshBatch
) -> None:
    top = min(height - 0.06, head + 0.22)
    off = t + CURTAIN_GAP
    rb = side * (off + 0.02)
    _rod(fr, a0 - 0.45, a1 + 0.45, rb, top + 0.03, batch)
    for c0, c1 in ((a0 - 0.42, a0 + 0.1), (a1 - 0.1, a1 + 0.42)):
        _pleats(fr, c0, c1, side * off, side, 0.02, top, batch)


def _rod(fr: Frame, a0: float, a1: float, b: float, z: float, batch: MeshBatch) -> None:
    """A 20 mm rod along the wall, with round ends."""
    seg = 10
    r = 0.01
    ang = [2 * math.pi * k / seg for k in range(seg)]
    ring0 = [fr.point(a0, b + r * math.cos(t), z + r * math.sin(t)) for t in ang]
    ring1 = [fr.point(a1, b + r * math.cos(t), z + r * math.sin(t)) for t in ang]
    for k in range(seg):
        j = (k + 1) % seg
        batch.face([ring0[k], ring1[k], ring1[j], ring0[j]], "metal_dark", smooth=True)
    batch.face(ring0, "metal_dark")
    batch.face(ring1[::-1], "metal_dark")


def _pleats(fr: Frame, c0: float, c1: float, b: float, side: int, z0: float, z1: float, batch: MeshBatch) -> None:
    """One curtain panel: a soft wave in plan, gathered so it is 2.2x its width."""
    steps = max(8, round((c1 - c0) / 0.025))
    depth = 0.035
    prev: tuple[tuple[float, float, float], tuple[float, float, float]] | None = None
    for k in range(steps + 1):
        u = c0 + (c1 - c0) * k / steps
        wave = depth * (0.5 + 0.5 * math.sin(k * math.pi / 2))
        bb = b + side * wave
        lo, hi = fr.point(u, bb, z0), fr.point(u, bb, z1)
        if prev is not None:
            quad = [prev[0], lo, hi, prev[1]] if side > 0 else [lo, prev[0], prev[1], hi]
            batch.face(quad, "curtain", smooth=True)
        prev = (lo, hi)


def _switch(fr: Frame, t: float, a0: float, a1: float, hinge: str, side: int, length: float, batch: MeshBatch) -> None:
    """A two-gang switch plate beside the door's latch edge."""
    a = a1 + 0.16 if hinge == "start" else a0 - 0.16
    if not (0.1 < a < length - 0.1):
        return
    b0, b1 = sorted((side * t, side * (t + 0.01)))
    batch.box(fr, a - 0.06, a + 0.06, b0, b1, 1.15, 1.25, "switch")
    bb0, bb1 = sorted((side * (t + 0.01), side * (t + 0.014)))
    for da in (-0.025, 0.025):
        batch.box(fr, a + da - 0.018, a + da + 0.018, bb0, bb1, 1.17, 1.23, "switch")


def downlights(level: Level, outdoor: Collection[RoomType]) -> list[tuple[Point, Room]]:
    """Positions of recessed downlights: an even grid inside each indoor room."""
    out: list[tuple[Point, Room]] = []
    for r in level.rooms:
        if r.type in outdoor or not r.ceiling:
            continue
        x0, y0, x1, y1 = g.bbox(r.polygon)
        nx = max(1, round((x1 - x0) / DOWNLIGHT_GRID))
        ny = max(1, round((y1 - y0) / DOWNLIGHT_GRID))
        for i in range(nx):
            for j in range(ny):
                p = (x0 + (i + 0.5) * (x1 - x0) / nx, y0 + (j + 0.5) * (y1 - y0) / ny)
                if g.point_in_polygon(p, r.polygon):
                    out.append((p, r))
    return out


def draw_downlights(points: Sequence[tuple[Point, Room]], height: float, batch: MeshBatch) -> None:
    """Flush trims (a thin white ring) around a glowing lens, just under the ceiling."""
    seg = 20
    ang = [2 * math.pi * k / seg for k in range(seg)]
    z = height - 0.006
    for (x, y), _r in points:
        cx, cy, _ = to_blender(x, y)
        ring = [(cx + TRIM_R * math.cos(t), cy + TRIM_R * math.sin(t), z) for t in ang]
        lens = [(cx + DOWNLIGHT_R * math.cos(t), cy + DOWNLIGHT_R * math.sin(t), z - 0.001) for t in ang]
        for k in range(seg):
            j = (k + 1) % seg
            batch.face([ring[k], lens[k], lens[j], ring[j]], "trim")
        batch.face(lens[::-1], "downlight")
