"""Walls, openings, floors, ceilings, columns and stairs for one level.

Any wall is a centre line at any angle with a thickness; openings, frames and
leaves are built in the wall's own frame and then placed on the plan.

All values are plan metres from ``plinth_planspec.resolve``; heights are
relative to the level's finished floor.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from plinth_planspec import geometry as g
from plinth_planspec.models import Level, Opening, OpeningType, Room, StairFlight, Wall, WallKind

from .mesh import Frame, MeshBatch

FRAME_W = 0.05  # window frame face width
FRAME_D = 0.06  # window frame depth
LEAF_T = 0.04  # door leaf thickness
LINING = 0.03  # door lining / architrave thickness


@dataclass
class LevelBatches:
    walls: MeshBatch
    frames: MeshBatch
    glass: MeshBatch
    doors: MeshBatch
    columns: MeshBatch
    stairs: MeshBatch


def build_walls(level: Level, b: LevelBatches) -> dict[str, str | None]:
    """Build every wall of a level; returns wall id -> outdoor side."""
    joins = g.wall_joins(level.walls)
    sides: dict[str, str | None] = {}
    for w in level.walls:
        length = g.wall_length(w)
        if length < 1e-4:
            continue
        outside = g.wall_outside_side(w, level.rooms)
        if w.kind == WallKind.EXTERIOR and outside is None:
            outside = _guess_outside(w, level)
        sides[w.id] = outside
        _wall_solid(w, length, joins[w.id], outside, level.slab or 0.15, b.walls)
        fr = Frame(w.start, g.wall_dir(w))
        for o in w.openings:
            _opening(w, o, fr, outside, b)
    return sides


def _guess_outside(w: Wall, level: Level) -> str | None:
    """For exterior walls with no rooms either side, pick the side away from the plan centre."""
    pts = [p for wall in level.walls for p in (wall.start, wall.end)]
    if not pts:
        return None
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    mid = g.point_on_wall(w, g.wall_length(w) / 2)
    n = g.left_normal(g.wall_dir(w))
    return "left" if g.dot(g.sub(mid, (cx, cy)), n) > 0 else "right"


def _wall_mats(w: Wall, outside: str | None) -> dict[str, str]:
    if w.kind == WallKind.PARAPET:
        side = "parapet"
        return {"b+": side, "b-": side, "a-": side, "a+": side, "z+": "wall_cap", "z-": "slab"}
    left = "wall_ext" if outside == "left" else "wall_int"
    right = "wall_ext" if outside == "right" else "wall_int"
    return {"b+": left, "b-": right, "a-": "wall_int", "a+": "wall_int", "z+": "wall_cap", "z-": "slab"}


def _wall_solid(w: Wall, length: float, join: g.WallJoin, outside: str | None, slab: float, batch: MeshBatch) -> None:
    fr = Frame(w.start, g.wall_dir(w))
    t = w.thickness / 2
    a_start, a_end = -join.start, length + join.end
    z0 = w.base if w.base > 0 else -slab
    z1 = w.base + (w.height or 3.0)
    mats = _wall_mats(w, outside)
    cursor = a_start
    for o in sorted(w.openings, key=lambda o: o.offset):
        s, h = o.sill or 0.0, o.head or z1
        oa0, oa1 = max(o.offset, a_start), min(o.offset + o.width, a_end)
        if oa0 > cursor:
            batch.box(fr, cursor, oa0, -t, t, z0, z1, mats)
        if s > 0:
            batch.box(
                fr, oa0, oa1, -t, t, z0, s, {**mats, "z+": "sill" if o.type == OpeningType.WINDOW else mats["b+"]}
            )
        if h < z1:
            batch.box(fr, oa0, oa1, -t, t, h, z1, {**mats, "z-": mats["b+"]})
        cursor = max(cursor, oa1)
    if a_end > cursor:
        batch.box(fr, cursor, a_end, -t, t, z0, z1, mats)


def _opening(w: Wall, o: Opening, fr: Frame, outside: str | None, b: LevelBatches) -> None:
    t = w.thickness / 2
    a0, a1 = o.offset, o.offset + o.width
    s, h = o.sill or 0.0, o.head or 2.1
    if o.type == OpeningType.WINDOW:
        _window(fr, a0, a1, t, s, h, o.panes, b)
    elif o.type == OpeningType.SLIDING_DOOR:
        _window(fr, a0, a1, t, s, h, max(2, o.panes), b, sliding=True)
    elif o.type == OpeningType.DOOR:
        _lining(fr, a0, a1, t, h, b.frames, "door_frame")
        _door_leaves(fr, o, a0, a1, t, h, b.doors)
    else:  # plain opening
        _lining(fr, a0, a1, t, h, b.frames, "door_frame" if h < 2.6 else "wall_int", architrave=h < 2.6)


def _window(
    fr: Frame, a0: float, a1: float, t: float, s: float, h: float, panes: int, b: LevelBatches, sliding: bool = False
) -> None:
    fd = FRAME_D / 2
    fw = FRAME_W
    F = b.frames
    F.box(fr, a0, a1, -fd, fd, s, s + fw, "frame")
    F.box(fr, a0, a1, -fd, fd, h - fw, h, "frame")
    F.box(fr, a0, a0 + fw, -fd, fd, s + fw, h - fw, "frame")
    F.box(fr, a1 - fw, a1, -fd, fd, s + fw, h - fw, "frame")
    n = max(1, panes)
    pw = (a1 - a0 - 2 * fw) / n
    for i in range(n):
        u0 = a0 + fw + i * pw
        off = ((i % 2) * 2 - 1) * 0.012 if sliding or n > 1 else 0.0
        b.glass.box(fr, u0, u0 + pw, off - 0.004, off + 0.004, s + fw, h - fw, "glass")
        if i > 0:
            F.box(fr, u0 - 0.02, u0 + 0.02, -fd * 0.8, fd * 0.8, s + fw, h - fw, "frame")
    if sliding and h - s > 1.5:
        # a slim handle rail at hand height
        F.box(fr, a0 + fw, a1 - fw, -fd * 1.1, fd * 1.1, 0.95, 0.98, "frame")
    if s > 0.05:
        # stone sill projecting past both faces
        F.box(fr, a0 - 0.04, a1 + 0.04, -t - 0.03, t + 0.03, s - 0.025, s, "sill")


def _lining(
    fr: Frame, a0: float, a1: float, t: float, h: float, batch: MeshBatch, mat: str, architrave: bool = True
) -> None:
    """Jamb and head lining plus a slim architrave on both wall faces."""
    e = 0.004
    batch.box(fr, a0 - e, a0 + LINING, -t - e, t + e, 0.0, h, mat)
    batch.box(fr, a1 - LINING, a1 + e, -t - e, t + e, 0.0, h, mat)
    batch.box(fr, a0, a1, -t - e, t + e, h - LINING, h + e, mat)
    if not architrave:
        return
    aw, ad = 0.06, 0.012
    for sb in (-1, 1):
        b0, b1 = sorted((sb * (t + e), sb * (t + e + ad)))
        batch.box(fr, a0 - aw, a0, b0, b1, 0.0, h + aw, mat)
        batch.box(fr, a1, a1 + aw, b0, b1, 0.0, h + aw, mat)
        batch.box(fr, a0 - aw, a1 + aw, b0, b1, h, h + aw, mat)


def _door_leaves(fr: Frame, o: Opening, a0: float, a1: float, t: float, h: float, batch: MeshBatch) -> None:
    sign = 1.0 if o.swing == "left" else -1.0
    ang = math.radians(o.open_angle)
    mat = o.finish if o.finish in ("teak", "door", "wood_dark", "wood_light") else "door"
    clear = (a1 - a0) - 2 * LINING
    leaf_w = clear / o.leaves - 0.006
    hinges = [("start", a0 + LINING + 0.003)] if o.hinge == "start" else [("end", a1 - LINING - 0.003)]
    if o.leaves == 2:
        hinges = [("start", a0 + LINING + 0.003), ("end", a1 - LINING - 0.003)]
    hb = sign * (t - LEAF_T / 2 - 0.005)
    for which, ha in hinges:
        along = 1.0 if which == "start" else -1.0
        # leaf direction in the wall frame (a, b), rotated toward the swing side
        da = along * math.cos(ang)
        db = sign * math.sin(ang)
        origin = fr.point(ha, hb)  # blender coords
        hx, hy = origin[0], -origin[1]
        # convert (da, db) in wall frame to a plan direction
        wdx, wdy = fr.direction
        lx, ly = wdy, -wdx
        pdx, pdy = wdx * da + lx * db, wdy * da + ly * db
        leaf = Frame((hx, hy), (pdx, pdy))
        batch.box(leaf, 0.0, leaf_w, -LEAF_T / 2, LEAF_T / 2, 0.01, h - 0.01, mat)
        # lever handles on both faces near the free edge
        for sb in (-1, 1):
            b0 = sb * (LEAF_T / 2)
            b1 = sb * (LEAF_T / 2 + 0.05)
            batch.box(leaf, leaf_w - 0.11, leaf_w - 0.07, min(b0, b1), max(b0, b1), 1.0, 1.03, "handle")
            batch.box(
                leaf,
                leaf_w - 0.2,
                leaf_w - 0.07,
                min(b1, b1 + sb * 0.015),
                max(b1, b1 + sb * 0.015),
                1.0,
                1.03,
                "handle",
            )


# ----------------------------------------------------------------- floors etc.
def build_floor(room: Room, slab: float, batch: MeshBatch) -> None:
    finish = room.floor.value if room.floor else "tile"
    batch.prism(room.polygon, -slab, 0.0, f"floor_{finish}", "slab", "slab")


def build_ceiling(room: Room, height: float, slab: float, roof: bool, batch: MeshBatch) -> None:
    if not room.ceiling:
        return
    batch.plane_down(room.polygon, height - 0.004, "ceiling")
    if roof:
        batch.prism(room.polygon, height, height + slab, "roof", "slab", None)


def build_columns(level: Level, batch: MeshBatch) -> None:
    slab = level.slab or 0.15
    for c in level.columns:
        w, d = c.size
        x, y = c.center
        batch.abox(x - w / 2, x + w / 2, y - d / 2, y + d / 2, -slab, c.height or (level.height or 3.0), "column")


def build_stair(s: StairFlight, batch: MeshBatch) -> None:
    length = g.dist(s.start, s.end)
    if length < 1e-3:
        return
    fr = Frame(s.start, g.unit(g.sub(s.end, s.start)))
    hw = s.width / 2
    dz = s.z_end - s.z_start
    base = min(s.z_start, s.z_end) - 0.18
    mats = {"*": "stair_riser", "z+": "stair_tread"}
    if abs(dz) < 1e-3:
        batch.box(fr, 0.0, length, -hw, hw, s.z_start - 0.18, s.z_start, mats)
        return
    n = s.steps or max(1, round(abs(dz) / 0.165))
    run = length / n
    for i in range(n):
        top = s.z_start + dz * (i + 1) / n
        nose = 0.025
        a0 = i * run - (nose if i > 0 else 0)
        batch.box(fr, a0, (i + 1) * run, -hw, hw, base, top, mats)
