"""Rule-based furnishing for rooms that do not list their own furniture.

The furnisher works in the room's own frame: the room is rotated so its
longest edge is axis-aligned, reduced to the largest clear rectangle, and the
four sides of that rectangle are annotated with door swings and low windows.
Each room type then follows a short "program" (bed against the quietest wall,
wardrobe on a free side, counters in an L, and so on). Every placement is
checked against what is already placed and against door keep-out zones, so a
program quietly drops an item that does not fit rather than blocking a door.

This keeps the first version deterministic and explainable. A model-driven
furnisher can replace ``furnish()`` later behind the same interface.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

from plinth_planspec import geometry as g
from plinth_planspec.models import Level, OpeningType, Room, RoomType

INSET = 0.1
CLEAR = 1e-6  # items may touch but not overlap


@dataclass(frozen=True)
class Placement:
    kind: str
    position: tuple[float, float]
    rotation: float
    size: tuple[float, float, float] | None = None
    variant: str | None = None


@dataclass
class Rect:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def w(self) -> float:
        return self.x1 - self.x0

    @property
    def h(self) -> float:
        return self.y1 - self.y0

    def hits(self, o: Rect, margin: float = 0.0) -> bool:
        """True if the rectangles overlap by more than ``margin``."""
        return not (
            self.x1 <= o.x0 + margin or o.x1 <= self.x0 + margin or self.y1 <= o.y0 + margin or o.y1 <= self.y0 + margin
        )

    def inside(self, o: Rect, tol: float = 1e-6) -> bool:
        return self.x0 >= o.x0 - tol and self.y0 >= o.y0 - tol and self.x1 <= o.x1 + tol and self.y1 <= o.y1 + tol


@dataclass
class Side:
    name: str  # top, bottom, left, right
    lo: float
    hi: float
    doors: list[tuple[float, float]] = field(default_factory=list)
    low_windows: list[tuple[float, float]] = field(default_factory=list)
    windows: list[tuple[float, float]] = field(default_factory=list)

    @property
    def length(self) -> float:
        return self.hi - self.lo

    def free(
        self, avoid_windows: bool = False, margin: float = 0.08, all_windows: bool = False
    ) -> list[tuple[float, float]]:
        blocks = [(a - margin, b + margin) for a, b in self.doors]
        if all_windows:
            blocks += self.windows
        elif avoid_windows:
            blocks += self.low_windows
        return _subtract((self.lo, self.hi), blocks)


ROTATION = {"top": 0.0, "bottom": 180.0, "left": 270.0, "right": 90.0}
OPPOSITE = {"top": "bottom", "bottom": "top", "left": "right", "right": "left"}


def _subtract(span: tuple[float, float], blocks: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    out = [span]
    for b0, b1 in blocks:
        nxt = []
        for a0, a1 in out:
            if b1 <= a0 or b0 >= a1:
                nxt.append((a0, a1))
                continue
            if b0 > a0:
                nxt.append((a0, b0))
            if b1 < a1:
                nxt.append((b1, a1))
        out = nxt
    return [s for s in out if s[1] - s[0] > 1e-3]


class Layout:
    """Places items in an axis-aligned room rectangle (room frame)."""

    def __init__(self, rect: Rect, sides: dict[str, Side], keepouts: list[Rect]):
        self.rect = rect
        self.sides = sides
        self.taken: list[Rect] = list(keepouts)
        self.items: list[Placement] = []

    # ------------------------------------------------------------ basics
    def footprint(self, side: str, along: float, w: float, d: float) -> tuple[Rect, tuple[float, float]]:
        r = self.rect
        if side == "top":
            return Rect(along - w / 2, r.y0, along + w / 2, r.y0 + d), (along, r.y0 + d / 2)
        if side == "bottom":
            return Rect(along - w / 2, r.y1 - d, along + w / 2, r.y1), (along, r.y1 - d / 2)
        if side == "left":
            return Rect(r.x0, along - w / 2, r.x0 + d, along + w / 2), (r.x0 + d / 2, along)
        return Rect(r.x1 - d, along - w / 2, r.x1, along + w / 2), (r.x1 - d / 2, along)

    def fits(self, fp: Rect, extra: Sequence[Rect] = ()) -> bool:
        if not fp.inside(self.rect):
            return False
        return not any(fp.hits(t, CLEAR) for t in [*self.taken, *extra])

    def add(
        self,
        kind: str,
        center: tuple[float, float],
        rot: float,
        size: tuple[float, float, float],
        fp: Rect | None,
        variant: str | None = None,
    ) -> None:
        self.items.append(Placement(kind, center, rot, size, variant))
        if fp is not None:
            self.taken.append(fp)

    def against(
        self,
        side: str,
        kind: str,
        w: float,
        d: float,
        h: float,
        align: str | float = "center",
        avoid_windows: bool = False,
        front_clear: float = 0.0,
        variant: str | None = None,
        min_w: float | None = None,
        all_windows: bool = False,
    ) -> Rect | None:
        """Place an item with its back to ``side``. Returns its footprint or None.

        ``avoid_windows`` keeps the item off low windows (sill under 1 m); ``all_windows``
        keeps it off every window, for pieces with something tall on the wall above them.
        """
        s = self.sides[side]
        spans = sorted(s.free(avoid_windows, all_windows=all_windows), key=lambda sp: sp[1] - sp[0], reverse=True)
        widths = [w] if min_w is None else [w, (w + min_w) / 2, min_w]
        for width in widths:
            for lo, hi in spans:
                if hi - lo < width:
                    continue
                for along in _candidates(lo, hi, width, align):
                    fp, center = self.footprint(side, along, width, d)
                    clear = self.footprint(side, along, width, d + front_clear)[0] if front_clear else fp
                    if self.fits(clear):
                        self.add(kind, center, ROTATION[side], (width, d, h), fp, variant)
                        return fp
        return None

    def free_spot(
        self,
        kind: str,
        w: float,
        d: float,
        h: float,
        target: tuple[float, float],
        rot: float = 0.0,
        clearance: float = 0.0,
        variant: str | None = None,
    ) -> Rect | None:
        """Place a free-standing item (table) as close to ``target`` as fits."""
        r = self.rect
        ww, dd = (d, w) if rot % 180 else (w, d)
        best: tuple[float, Rect, tuple[float, float]] | None = None
        steps = 14
        for i in range(steps + 1):
            for j in range(steps + 1):
                cx = r.x0 + ww / 2 + clearance + (r.w - ww - 2 * clearance) * i / steps
                cy = r.y0 + dd / 2 + clearance + (r.h - dd - 2 * clearance) * j / steps
                fp = Rect(cx - ww / 2, cy - dd / 2, cx + ww / 2, cy + dd / 2)
                grown = Rect(fp.x0 - clearance, fp.y0 - clearance, fp.x1 + clearance, fp.y1 + clearance)
                if not self.fits(fp) or any(grown.hits(t, CLEAR) for t in self.taken):
                    continue
                dist = math.hypot(cx - target[0], cy - target[1])
                if best is None or dist < best[0]:
                    best = (dist, fp, (cx, cy))
        if best is None:
            return None
        self.add(kind, best[2], rot, (w, d, h), best[1], variant)
        return best[1]

    def corners(self, kind: str, size: float, h: float, count: int) -> None:
        r = self.rect
        placed = 0
        for cx, cy in ((r.x1, r.y1), (r.x0, r.y1), (r.x1, r.y0), (r.x0, r.y0)):
            if placed >= count:
                return
            px = cx - size / 2 - 0.05 if cx == r.x1 else cx + size / 2 + 0.05
            py = cy - size / 2 - 0.05 if cy == r.y1 else cy + size / 2 + 0.05
            fp = Rect(px - size / 2, py - size / 2, px + size / 2, py + size / 2)
            if self.fits(fp):
                self.add(kind, (px, py), 0.0, (size, size, h), fp)
                placed += 1

    def rank_sides(self, prefer_windows: bool = False, avoid_doors: bool = True) -> list[str]:
        def score(name: str) -> tuple[float, ...]:
            s = self.sides[name]
            door = len(s.doors) if avoid_doors else 0
            win = len(s.low_windows)
            free = max((b - a for a, b in s.free(not prefer_windows)), default=0.0)
            return (-door, (win if prefer_windows else -win), free)

        return sorted(self.sides, key=score, reverse=True)

    def depth_of(self, side: str) -> float:
        return self.rect.h if side in ("top", "bottom") else self.rect.w


def _candidates(lo: float, hi: float, w: float, align: str | float) -> list[float]:
    mid = (lo + hi) / 2
    first = lo + w / 2
    last = hi - w / 2
    if isinstance(align, float):
        base = min(max(align, first), last)
    else:
        base = {"center": mid, "start": first, "end": last}[align]
    out = [base]
    step = max(0.1, (last - first) / 10)
    k = 1
    while first + 1e-9 < last and k <= 10:
        for c in (base - k * step, base + k * step):
            if first - 1e-9 <= c <= last + 1e-9:
                out.append(c)
        k += 1
    return out


# =========================================================== room frame setup
def _room_frame(room: Room) -> tuple[float, list[tuple[float, float]]]:
    poly = room.polygon
    best, ang = -1.0, 0.0
    for i, a in enumerate(poly):
        b = poly[(i + 1) % len(poly)]
        ln = g.dist(a, b)
        if ln > best:
            best, ang = ln, math.atan2(b[1] - a[1], b[0] - a[0])
    ang = (ang + math.pi / 4) % (math.pi / 2) - math.pi / 4
    c, s = math.cos(-ang), math.sin(-ang)
    local = [(x * c - y * s, x * s + y * c) for x, y in poly]
    return ang, local


def _to_local(p: tuple[float, float], ang: float) -> tuple[float, float]:
    c, s = math.cos(-ang), math.sin(-ang)
    return (p[0] * c - p[1] * s, p[0] * s + p[1] * c)


def _to_plan(p: tuple[float, float], ang: float) -> tuple[float, float]:
    c, s = math.cos(ang), math.sin(ang)
    return (p[0] * c - p[1] * s, p[0] * s + p[1] * c)


def _clear_rect(local: list[tuple[float, float]]) -> Rect:
    x0, y0, x1, y1 = g.bbox(local)
    bb = Rect(x0, y0, x1, y1)
    if g.area(local) >= 0.9 * bb.w * bb.h:
        return bb
    xs = sorted({p[0] for p in local})
    ys = sorted({p[1] for p in local})
    best, best_a = bb, -1.0
    for i, xa in enumerate(xs):
        for xb in xs[i + 1 :]:
            for k, ya in enumerate(ys):
                for yb in ys[k + 1 :]:
                    a = (xb - xa) * (yb - ya)
                    if a <= best_a:
                        continue
                    r = Rect(xa, ya, xb, yb)
                    if _rect_in_poly(r, local):
                        best, best_a = r, a
    return best


def _rect_in_poly(r: Rect, poly: list[tuple[float, float]]) -> bool:
    e = 1e-4
    pts = [
        (r.x0 + e, r.y0 + e), (r.x1 - e, r.y0 + e), (r.x1 - e, r.y1 - e), (r.x0 + e, r.y1 - e),
        ((r.x0 + r.x1) / 2, r.y0 + e), ((r.x0 + r.x1) / 2, r.y1 - e),
        (r.x0 + e, (r.y0 + r.y1) / 2), (r.x1 - e, (r.y0 + r.y1) / 2), ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2),
    ]  # fmt: skip
    return all(g.point_in_polygon(p, poly) for p in pts)


def _annotate(level: Level, ang: float, rect: Rect) -> tuple[dict[str, Side], list[Rect]]:
    sides = {
        "top": Side("top", rect.x0, rect.x1),
        "bottom": Side("bottom", rect.x0, rect.x1),
        "left": Side("left", rect.y0, rect.y1),
        "right": Side("right", rect.y0, rect.y1),
    }
    keep: list[Rect] = []
    for w in level.walls:
        if g.wall_length(w) < 1e-3:
            continue
        reach = w.thickness / 2 + INSET + 0.35
        for o in w.openings:
            p0 = _to_local(g.point_on_wall(w, o.offset), ang)
            p1 = _to_local(g.point_on_wall(w, o.offset + o.width), ang)
            is_door = o.type in (OpeningType.DOOR, OpeningType.SLIDING_DOOR, OpeningType.OPENING)
            for name, s in sides.items():
                if name in ("top", "bottom"):
                    line = rect.y0 if name == "top" else rect.y1
                    if abs(p0[1] - line) > reach or abs(p1[1] - line) > reach:
                        continue
                    a, b = sorted((p0[0], p1[0]))
                else:
                    line = rect.x0 if name == "left" else rect.x1
                    if abs(p0[0] - line) > reach or abs(p1[0] - line) > reach:
                        continue
                    a, b = sorted((p0[1], p1[1]))
                if b <= s.lo or a >= s.hi:
                    continue
                a, b = max(a, s.lo), min(b, s.hi)
                if is_door:
                    s.doors.append((a, b))
                    depth = max(0.9, (o.width / o.leaves) + 0.1) if o.type == OpeningType.DOOR else 0.8
                    keep.append(_strip(rect, name, a, b, depth))
                else:
                    s.windows.append((a, b))
                    if (o.sill or 0) < 1.0:
                        s.low_windows.append((a, b))
    return sides, keep


def _strip(rect: Rect, side: str, a: float, b: float, depth: float) -> Rect:
    if side == "top":
        return Rect(a, rect.y0, b, rect.y0 + depth)
    if side == "bottom":
        return Rect(a, rect.y1 - depth, b, rect.y1)
    if side == "left":
        return Rect(rect.x0, a, rect.x0 + depth, b)
    return Rect(rect.x1 - depth, a, rect.x1, b)


# =================================================================== programs
def _bedroom(L: Layout, kind: RoomType) -> None:
    short = min(L.rect.w, L.rect.h)
    if (kind == RoomType.KIDS_BEDROOM and short < 3.0) or short < 2.6:
        beds = [(1.05, 2.0)]
    elif kind == RoomType.MASTER_BEDROOM and short >= 3.4:
        beds = [(1.85, 2.15), (1.6, 2.1), (1.4, 2.0)]
    else:
        beds = [(1.6, 2.1), (1.4, 2.0), (1.05, 2.0)]
    bed_side = None
    # Biggest bed that fits first; for each size prefer a comfortable walkway, then
    # nightstands, then keeping the headboard off low windows.
    attempts = [
        (bw, bd, stands, avoid, clear)
        for bw, bd in beds
        for clear in (0.6, 0.35)
        for stands in (True, False)
        for avoid in (True, False)
    ]
    for bw, bd, stands, avoid, clear in attempts:
        span = bw + (1.06 if stands else 0.0)
        for side in L.rank_sides():
            if L.depth_of(side) < bd + clear:
                continue
            fp = L.against(side, "bed", span, bd, 1.05, avoid_windows=avoid, front_clear=clear)
            if fp is None:
                continue
            placed = L.items.pop()
            L.taken.pop()
            along = placed.position[0] if side in ("top", "bottom") else placed.position[1]
            fp_bed, center = L.footprint(side, along, bw, bd)
            L.add("bed", center, ROTATION[side], (bw, bd, 1.05), fp_bed)
            if stands:
                for sgn in (-1, 1):
                    _beside(L, side, center, bw, sgn, "nightstand", 0.48, 0.4, 0.5)
            bed_side = side
            break
        if bed_side is not None:
            break
    if bed_side is None:
        return
    for side in L.rank_sides():
        if side == bed_side:
            continue
        if L.against(side, "wardrobe", 2.4, 0.6, 2.2, align="end", avoid_windows=True, front_clear=0.55, min_w=1.0):
            break
    if kind == RoomType.MASTER_BEDROOM:
        _mirrored(L, [s for s in L.rank_sides() if s != bed_side], "dresser", 1.1, 0.45, 0.8, 0.5, 0.8)
    L.corners("plant", 0.45, 1.1, 1)


def _mirrored(
    L: Layout, sides: list[str], kind: str, w: float, d: float, h: float, front_clear: float, min_w: float
) -> bool:
    """Place a piece that hangs a mirror on the wall above it (dresser, vanity).

    A wall clear of windows is tried first. Where the piece has to stand under a window
    it goes without its mirror, which would otherwise hang across the glass.
    """
    for side in sides:
        if L.against(side, kind, w, d, h, front_clear=front_clear, min_w=min_w, all_windows=True):
            return True
    for side in sides:
        if L.against(side, kind, w, d, h, front_clear=front_clear, min_w=min_w, variant="no_mirror"):
            return True
    return False


def _beside(
    L: Layout, side: str, center: tuple[float, float], bw: float, sgn: int, kind: str, w: float, d: float, h: float
) -> None:
    along = (center[0] if side in ("top", "bottom") else center[1]) + sgn * (bw / 2 + 0.04 + w / 2)
    fp, c = L.footprint(side, along, w, d)
    if L.fits(fp):
        L.add(kind, c, ROTATION[side], (w, d, h), fp)


def _living(L: Layout, has_dining_room: bool) -> None:
    deep = [s for s in L.rank_sides() if L.depth_of(s) >= 3.0]
    sofa_side = None
    for side in deep or L.rank_sides():
        sw = 2.2 if L.sides[side].length >= 3.0 else 1.6
        if L.against(side, "sofa", sw, 0.92, 0.82, avoid_windows=False, front_clear=0.4):
            sofa_side = side
            break
    if sofa_side is None:
        L.corners("plant", 0.5, 1.4, 2)
        return
    sofa = L.items[-1]
    opp = OPPOSITE[sofa_side]
    along = sofa.position[0] if sofa_side in ("top", "bottom") else sofa.position[1]
    L.against(opp, "tv_unit", 1.9, 0.42, 0.55, align=float(along), min_w=1.4)
    gap = 0.45
    if sofa_side == "top":
        target = (sofa.position[0], L.rect.y0 + 0.92 + gap + 0.3)
    elif sofa_side == "bottom":
        target = (sofa.position[0], L.rect.y1 - 0.92 - gap - 0.3)
    elif sofa_side == "left":
        target = (L.rect.x0 + 0.92 + gap + 0.3, sofa.position[1])
    else:
        target = (L.rect.x1 - 0.92 - gap - 0.3, sofa.position[1])
    rot = 0.0 if sofa_side in ("top", "bottom") else 90.0
    table = L.free_spot("coffee_table", 1.1, 0.6, 0.4, target, rot)
    if table is not None:
        cx, cy = (table.x0 + table.x1) / 2, (table.y0 + table.y1) / 2
        rw, rd = 2.6, 1.8
        L.items.insert(0, Placement("rug", (cx, cy), rot, (rw, rd, 0.012)))
    area = L.rect.w * L.rect.h
    if not has_dining_room and area >= 22:
        far = (
            (L.rect.x0 + L.rect.x1) / 2,
            L.rect.y1 - 1.2 if sofa_side == "top" else L.rect.y0 + 1.2,
        )
        if sofa_side in ("left", "right"):
            far = (L.rect.x1 - 1.2 if sofa_side == "left" else L.rect.x0 + 1.2, (L.rect.y0 + L.rect.y1) / 2)
        L.free_spot("dining_table", 1.5, 0.85, 0.75, far, 0.0, clearance=0.55, variant="4")
    L.corners("plant", 0.5, 1.4, 2)


def _dining(L: Layout) -> None:
    long_x = L.rect.w >= L.rect.h
    big = min(L.rect.w, L.rect.h) >= 2.9 and max(L.rect.w, L.rect.h) >= 3.3
    w, d = (1.8, 0.9) if big else (1.2, 0.8)
    rot = 0.0 if long_x else 90.0
    center = ((L.rect.x0 + L.rect.x1) / 2, (L.rect.y0 + L.rect.y1) / 2)
    L.free_spot("dining_table", w, d, 0.75, center, rot, clearance=0.55, variant="6" if big else "4")
    L.corners("plant", 0.45, 1.2, 1)


def _kitchen(L: Layout) -> None:
    order = L.rank_sides()
    main = order[0]
    adj = [s for s in order[1:] if s not in (main, OPPOSITE[main])]
    second = adj[0] if adj else None
    # fridge at the far end of the second run
    if second is not None:
        L.against(second, "fridge", 0.72, 0.7, 1.85, align="end", front_clear=0.6)
    runs: list[tuple[str, Rect]] = []
    for side in [main] + ([second] if second else []):
        for lo, hi in L.sides[side].free():
            a = lo
            while a < hi - 0.55:
                width = hi - a
                fp, center = L.footprint(side, a + width / 2, width, 0.6)
                # trim the run until it stops colliding (corner with the first run, fridge)
                while width >= 0.6 and not L.fits(fp):
                    width -= 0.1
                    fp, center = L.footprint(side, a + width / 2, width, 0.6)
                if width >= 0.6:
                    L.add("counter", center, ROTATION[side], (width, 0.6, 0.9), fp)
                    runs.append((side, fp))
                    a += width + 0.05
                else:
                    a += 0.1
    if not runs:
        return
    side0, fp0 = max(runs, key=lambda r: max(r[1].w, r[1].h))
    s = L.sides[side0]
    lo, hi = (fp0.x0, fp0.x1) if side0 in ("top", "bottom") else (fp0.y0, fp0.y1)
    win = [((a + b) / 2) for a, b in s.windows if lo <= (a + b) / 2 <= hi]
    sink_at = win[0] if win else lo + (hi - lo) * 0.3
    hob_at = hi - 0.55 if abs((hi - 0.55) - sink_at) > 0.9 else lo + 0.45
    for kind, at, w in (("sink", sink_at, 0.75), ("hob", hob_at, 0.75)):
        _, c = L.footprint(side0, at, w, 0.6)
        L.items.append(Placement(kind, c, ROTATION[side0], (w, 0.5, 0.9)))
    # upper cabinets on the main run where there is no window
    for a, b in _subtract((lo, hi), [(x0 - 0.1, x1 + 0.1) for x0, x1 in s.windows] + [(hob_at - 0.5, hob_at + 0.5)]):
        if b - a >= 0.5:
            _, c = L.footprint(side0, (a + b) / 2, b - a, 0.35)
            L.items.append(Placement("upper_cabinet", c, ROTATION[side0], (b - a, 0.35, 0.7)))


def _bath(L: Layout) -> None:
    order = L.rank_sides()
    big = L.rect.w * L.rect.h >= 3.0 and min(L.rect.w, L.rect.h) >= 1.5
    if big:
        far = order[0]
        L.against(far, "shower", 0.9, 0.9, 2.0, align="end")
    for side in order:
        if L.against(side, "wc", 0.4, 0.68, 0.8, align="start", front_clear=0.25):
            break
    _mirrored(L, order, "vanity", 0.7, 0.48, 0.85, 0.3, 0.55)


def _study(L: Layout) -> None:
    for side in L.rank_sides(prefer_windows=True):
        s = L.sides[side]
        align: str | float = float((s.windows[0][0] + s.windows[0][1]) / 2) if s.windows else "center"
        if L.against(side, "desk", 1.2, 0.6, 0.75, align=align, front_clear=0.7):
            break
    for side in L.rank_sides():
        if L.against(side, "bookshelf", 1.2, 0.35, 1.9, avoid_windows=True, front_clear=0.4, min_w=0.8):
            break
    L.corners("plant", 0.45, 1.1, 1)


def _outdoor(L: Layout) -> None:
    for side in L.rank_sides(avoid_doors=True):
        if L.depth_of(side) < 1.1:
            continue
        fp = L.against(side, "lounge_chair", 1.6, 0.7, 0.75)
        if fp is not None:
            p = L.items.pop()
            L.taken.pop()
            along = p.position[0] if side in ("top", "bottom") else p.position[1]
            for k, off in (("lounge_chair", -0.5), ("side_table", 0.0), ("lounge_chair", 0.5)):
                w = 0.45 if k == "side_table" else 0.65
                d = 0.45 if k == "side_table" else 0.7
                f, c = L.footprint(side, along + off * 1.5, w, d)
                if L.fits(f):
                    L.add(k, c, ROTATION[side], (w, d, 0.55 if k == "side_table" else 0.75), f)
            break
    L.corners("plant", 0.5, 1.2, 2)


def _utility(L: Layout) -> None:
    order = L.rank_sides()
    for side in order:
        if L.against(side, "washing_machine", 0.6, 0.6, 0.85, align="start", front_clear=0.5):
            break
    for side in order:
        if L.against(side, "counter", 1.2, 0.6, 0.9, front_clear=0.5, min_w=0.7):
            break


def _pooja(L: Layout) -> None:
    for side in L.rank_sides():
        if L.against(side, "pooja_unit", min(1.4, L.sides[side].length - 0.3), 0.45, 0.9, min_w=0.6):
            break


def _store(L: Layout) -> None:
    for side in L.rank_sides():
        if L.against(side, "shelf", min(2.0, L.sides[side].length), 0.4, 2.0, min_w=0.8):
            break


def _foyer(L: Layout) -> None:
    L.corners("plant", 0.45, 1.2, 1)


def _parking(L: Layout) -> None:
    rot = 0.0 if L.rect.h >= L.rect.w else 90.0
    center = ((L.rect.x0 + L.rect.x1) / 2, (L.rect.y0 + L.rect.y1) / 2)
    L.free_spot("car", 1.8, 4.3, 1.45, center, rot)


def furnish(room: Room, level: Level) -> list[Placement]:
    """Placements for one room, in plan metres."""
    if not room.furnish:
        return []
    ang, local = _room_frame(room)
    rect = _clear_rect(local)
    rect = Rect(rect.x0 + INSET, rect.y0 + INSET, rect.x1 - INSET, rect.y1 - INSET)
    if rect.w < 0.8 or rect.h < 0.8:
        return []
    sides, keep = _annotate(level, ang, rect)
    L = Layout(rect, sides, keep)
    t = room.type
    has_dining = any(r.type == RoomType.DINING for r in level.rooms)
    if t in (RoomType.BEDROOM, RoomType.MASTER_BEDROOM, RoomType.KIDS_BEDROOM):
        _bedroom(L, t)
    elif t == RoomType.LIVING:
        _living(L, has_dining)
    elif t == RoomType.DINING:
        _dining(L)
    elif t == RoomType.KITCHEN:
        _kitchen(L)
    elif t in (RoomType.BATHROOM, RoomType.TOILET):
        _bath(L)
    elif t == RoomType.STUDY:
        _study(L)
    elif t in (RoomType.BALCONY, RoomType.TERRACE):
        _outdoor(L)
    elif t == RoomType.UTILITY:
        _utility(L)
    elif t == RoomType.POOJA:
        _pooja(L)
    elif t == RoomType.STORE:
        _store(L)
    elif t in (RoomType.FOYER, RoomType.OTHER):
        _foyer(L)
    elif t == RoomType.PARKING:
        _parking(L)
    deg = math.degrees(ang)
    return [Placement(p.kind, _to_plan(p.position, ang), (p.rotation + deg) % 360, p.size, p.variant) for p in L.items]
