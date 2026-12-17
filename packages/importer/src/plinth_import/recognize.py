"""Lines, arcs and text in metres -> a Plinth plan. Pure geometry, fully deterministic.

The steps, in order:

1. group the lines by direction, and within a direction by their offset;
2. pair parallel lines 7 to 50 cm apart into wall *pieces* (a pair with more
   lines between its faces is a window, the glazing);
3. chain collinear pieces into walls; a break in both faces is an opening, and
   a swing arc at one end of it makes it a door;
4. carry wall ends to the centre line of the wall they meet;
5. walls with nothing beyond them on one side are exterior;
6. rooms are the closed spaces between wall centre lines, named from the text in them.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polygonize, unary_union

from .drawing import Arc, Drawing, Label, Seg

MIN_THICK, MAX_THICK = 0.07, 0.5  # a wall's faces are this far apart
MIN_PIECE = 0.15  # shortest stretch of two faces that counts as wall
MAX_PASSAGE = 1.8  # widest plain opening without a door arc
MAX_DOOR = 2.6
ANGLE_TOL = math.radians(1.0)
OFFSET_TOL = 0.02
MIN_ROOM = 1.0  # square metres


@dataclass
class _Line:
    off: float
    t0: float
    t1: float


@dataclass
class _Piece:
    lo: float  # offset of one face
    hi: float  # offset of the other
    t0: float
    t1: float
    window: bool = False

    @property
    def mid(self) -> float:
        return (self.lo + self.hi) / 2

    @property
    def thick(self) -> float:
        return self.hi - self.lo


@dataclass
class _Opening:
    kind: str  # door | window | opening
    t0: float
    t1: float
    hinge_t: float | None = None  # where the door's hinge is, along the wall
    swing_sign: float = 0.0  # +1 / -1: which side of the wall the leaf opens to (along the normal)


@dataclass
class _Wall:
    theta: float
    off: float
    t0: float
    t1: float
    thick: float
    openings: list[_Opening] = field(default_factory=list)
    kind: str = "interior"

    @property
    def u(self) -> tuple[float, float]:
        return math.cos(self.theta), math.sin(self.theta)

    @property
    def n(self) -> tuple[float, float]:
        return -math.sin(self.theta), math.cos(self.theta)

    def at(self, t: float) -> tuple[float, float]:
        (ux, uy), (nx, ny) = self.u, self.n
        return ux * t + nx * self.off, uy * t + ny * self.off

    @property
    def p0(self) -> tuple[float, float]:
        return self.at(self.t0)

    @property
    def p1(self) -> tuple[float, float]:
        return self.at(self.t1)


# ---------- 1. direction groups ----------


def _direction_groups(segs: list[Seg]) -> list[tuple[float, list[Seg]]]:
    items = []
    for s in segs:
        if s.length < 0.05:
            continue
        th = math.atan2(s.y1 - s.y0, s.x1 - s.x0) % math.pi
        if th > math.pi - ANGLE_TOL:
            th -= math.pi
        items.append((th, s))
    items.sort(key=lambda it: it[0])
    groups: list[list[tuple[float, Seg]]] = []
    for th, s in items:
        if groups and th - groups[-1][-1][0] <= ANGLE_TOL:
            groups[-1].append((th, s))
        else:
            groups.append([(th, s)])
    out = []
    for g in groups:
        th = sum(t for t, _ in g) / len(g)
        out.append((th, [s for _, s in g]))
    return out


def _project(theta: float, s: Seg) -> _Line:
    ux, uy = math.cos(theta), math.sin(theta)
    nx, ny = -uy, ux
    a, b = s.x0 * ux + s.y0 * uy, s.x1 * ux + s.y1 * uy
    off = ((s.x0 + s.x1) * nx + (s.y0 + s.y1) * ny) / 2
    return _Line(off, min(a, b), max(a, b))


# ---------- 2. wall pieces ----------


def _pieces(lines: list[_Line]) -> list[_Piece]:
    lines = sorted(lines, key=lambda ln: ln.off)
    cands: list[_Piece] = []
    for i, a in enumerate(lines):
        for b in lines[i + 1 :]:
            d = b.off - a.off
            if d < MIN_THICK:
                continue
            if d > MAX_THICK:
                break
            t0, t1 = max(a.t0, b.t0), min(a.t1, b.t1)
            if t1 - t0 >= MIN_PIECE:
                cands.append(_Piece(a.off, b.off, t0, t1))
    # glazing: more lines between the two faces, along most of the piece
    for p in cands:
        span = p.t1 - p.t0
        for c in lines:
            if p.lo + OFFSET_TOL < c.off < p.hi - OFFSET_TOL and min(c.t1, p.t1) - max(c.t0, p.t0) >= 0.5 * span:
                p.window = True
                break
    # a pair that lies inside another (two glazing lines, or a glazing line and a face) is part of it
    keep = []
    for p in cands:
        inside = any(
            q is not p
            and q.lo - 1e-6 <= p.lo
            and p.hi <= q.hi + 1e-6
            and q.thick > p.thick + 1e-6
            and q.t0 - 0.02 <= p.t0
            and p.t1 <= q.t1 + 0.02
            for q in cands
        )
        if not inside:
            keep.append(p)
    return keep


# ---------- 3. chains -> walls with openings ----------


def _covered(lines: list[_Line], off: float, g0: float, g1: float) -> bool:
    """Is the stretch g0..g1 drawn as one continuous face at this offset?"""
    spans = sorted((ln.t0, ln.t1) for ln in lines if abs(ln.off - off) <= OFFSET_TOL)
    reach = g0 + 0.01
    for a, b in spans:
        if a <= reach + 0.005:
            reach = max(reach, b)
    return reach >= g1 - 0.01


def _door_arc(arcs: list[Arc], theta: float, piece_lo: float, piece_hi: float, g0: float, g1: float) -> _Opening | None:
    ux, uy = math.cos(theta), math.sin(theta)
    nx, ny = -uy, ux
    width = g1 - g0
    best: tuple[float, _Opening] | None = None
    for a in arcs:
        if not (0.45 * width <= a.r <= 1.35 * width):
            continue
        t = a.cx * ux + a.cy * uy
        o = a.cx * nx + a.cy * ny
        if not (piece_lo - 0.2 <= o <= piece_hi + 0.2):
            continue
        dist = min(abs(t - g0), abs(t - g1))
        if dist > 0.25:
            continue
        mx, my = a.mid()
        side = (mx * nx + my * ny) - (piece_lo + piece_hi) / 2
        op = _Opening(
            "door", g0, g1, hinge_t=g0 if abs(t - g0) <= abs(t - g1) else g1, swing_sign=1.0 if side > 0 else -1.0
        )
        if best is None or dist < best[0]:
            best = (dist, op)
    return best[1] if best else None


def _walls_in_direction(theta: float, lines: list[_Line], arcs: list[Arc]) -> list[_Wall]:
    pieces = _pieces(lines)
    # group pieces by centre line (windows sit on the same centre line as their wall)
    pieces.sort(key=lambda p: p.mid)
    rows: list[list[_Piece]] = []
    for p in pieces:
        if rows and abs(p.mid - rows[-1][-1].mid) <= 0.05:
            rows[-1].append(p)
        else:
            rows.append([p])
    walls: list[_Wall] = []
    for row in rows:
        row.sort(key=lambda p: p.t0)
        solid = [p for p in row if not p.window]
        thick = sorted(p.thick for p in solid)[len(solid) // 2] if solid else row[0].thick
        mid = sorted(p.mid for p in row)[len(row) // 2]
        lo, hi = mid - thick / 2, mid + thick / 2
        cur: _Wall | None = None
        for p in row:
            if cur is None:
                cur = _Wall(theta, mid, p.t0, p.t1, thick)
            else:
                gap = p.t0 - cur.t1
                if gap > 0.02:
                    if _covered(lines, lo, cur.t1, p.t0) or _covered(lines, hi, cur.t1, p.t0):
                        pass  # a wall meeting this one breaks a face, not an opening
                    elif gap <= MAX_DOOR and (door := _door_arc(arcs, theta, lo, hi, cur.t1, p.t0)):
                        cur.openings.append(door)
                    elif gap <= MAX_PASSAGE:
                        cur.openings.append(_Opening("opening", cur.t1, p.t0))
                    else:
                        walls.append(cur)
                        cur = _Wall(theta, mid, p.t0, p.t1, thick)
                        if p.window:
                            cur.openings.append(_Opening("window", p.t0, p.t1))
                        continue
                cur.t1 = max(cur.t1, p.t1)
            if p.window:
                last = cur.openings[-1] if cur.openings else None
                if last and last.kind == "window" and p.t0 <= last.t1 + 0.02:
                    last.t1 = max(last.t1, p.t1)
                else:
                    cur.openings.append(_Opening("window", p.t0, p.t1))
        if cur is not None:
            walls.append(cur)
    # a wall that is all window (a bay drawn on its own) still needs a wall around it
    return [w for w in walls if w.t1 - w.t0 >= 0.3]


# ---------- 4. junctions ----------


def _intersect(a: _Wall, b: _Wall) -> tuple[float, float] | None:
    (ax, ay), (ux, uy) = a.p0, a.u
    (bx, by), (vx, vy) = b.p0, b.u
    den = ux * vy - uy * vx
    if abs(den) < math.sin(math.radians(20)):
        return None
    s = ((bx - ax) * vy - (by - ay) * vx) / den
    return ax + ux * s, ay + uy * s


def _join(walls: list[_Wall]) -> None:
    for w in walls:
        for end in (0, 1):
            t_end = w.t0 if end == 0 else w.t1
            best: tuple[float, float] | None = None
            for o in walls:
                if o is w:
                    continue
                x = _intersect(w, o)
                if x is None:
                    continue
                ux, uy = w.u
                tx = x[0] * ux + x[1] * uy
                reach = o.thick / 2 + w.thick + 0.1
                if abs(tx - t_end) > reach:
                    continue
                # outward only, or a small trim back to a centre line just inside
                outward = (tx - t_end) if end == 1 else (t_end - tx)
                if outward < -(o.thick / 2 + 0.05):
                    continue
                ox, oy = o.u
                to = x[0] * ox + x[1] * oy
                if not (o.t0 - w.thick / 2 - 0.1 <= to <= o.t1 + w.thick / 2 + 0.1):
                    continue
                if best is None or abs(tx - t_end) < abs(best[0] - t_end):
                    best = (tx, 0.0)
            if best is not None:
                if end == 0:
                    w.t0 = min(best[0], w.t1 - 0.05)
                else:
                    w.t1 = max(best[0], w.t0 + 0.05)


# ---------- 5. exterior ----------


def _classify(walls: list[_Wall]) -> None:
    lines = [LineString([w.p0, w.p1]) for w in walls]
    for i, w in enumerate(walls):
        mx, my = w.at((w.t0 + w.t1) / 2)
        nx, ny = w.n
        others = [ln for j, ln in enumerate(lines) if j != i]
        for sign in (1, -1):
            start = (mx + nx * sign * (w.thick / 2 + 0.01), my + ny * sign * (w.thick / 2 + 0.01))
            ray = LineString([start, (mx + nx * sign * 500, my + ny * sign * 500)])
            if not any(ray.intersects(o) for o in others):
                w.kind = "exterior"
                break


# ---------- 6. rooms ----------

ROOM_WORDS: list[tuple[str, str]] = [
    (r"master|m\.?\s*bed|mbr", "master_bedroom"),
    (r"kid|child", "kids_bedroom"),
    (r"bed|br\b|guest", "bedroom"),
    (r"living|lounge|drawing|family|hall", "living"),
    (r"dining|dinning", "dining"),
    (r"kitchen|kit\b|pantry", "kitchen"),
    (r"toilet|wc\b|w\.c|powder", "toilet"),
    (r"bath|t\s*&\s*b|shower", "bathroom"),
    (r"study|office|library|work", "study"),
    (r"balcony|sit\s*out|deck", "balcony"),
    (r"utility|wash|laundry", "utility"),
    (r"foyer|entr|lobby|vestibule", "foyer"),
    (r"passage|corridor|lobby", "corridor"),
    (r"pooja|puja|prayer|mandir", "pooja"),
    (r"store|storage|closet|wardrobe|dress", "store"),
    (r"stair", "staircase"),
    (r"parking|car|garage|porch", "parking"),
    (r"terrace|open\s*to\s*sky|ots", "terrace"),
]


def room_type(text: str) -> str | None:
    t = text.lower()
    for pat, kind in ROOM_WORDS:
        if re.search(pat, t):
            return kind
    return None


def _is_name(text: str) -> bool:
    letters = sum(c.isalpha() for c in text)
    digits = sum(c.isdigit() for c in text)
    return letters >= 2 and letters >= digits


def _rooms(walls: list[_Wall], labels: list[Label]) -> list[tuple[Polygon, str, str]]:
    if not walls:
        return []

    # overshoot each centre line a little so every junction is a crossing; the stubs are dropped as dangles
    def line(w: _Wall) -> LineString:
        return LineString([w.at(w.t0 - 0.02), w.at(w.t1 + 0.02)])

    net = unary_union([line(w) for w in walls])
    polys = [p for p in polygonize(net) if p.area >= MIN_ROOM]
    named = [lb for lb in labels if _is_name(lb.text)]
    out = []
    for poly in sorted(polys, key=lambda p: (round(p.centroid.y, 3), round(p.centroid.x, 3))):
        inside = [lb for lb in named if poly.contains(Point(lb.x, lb.y))]
        typed = [lb for lb in inside if room_type(lb.text)]
        pick = max(typed or inside, key=lambda lb: lb.height, default=None)
        if pick is None:
            out.append((poly, "", "other"))
        else:
            name = " ".join(pick.text.split()).title()[:80]
            out.append((poly, name, room_type(pick.text) or "other"))
    return out


# ---------- the whole thing ----------


def recognize(drawing: Drawing, name: str = "Imported plan") -> dict[str, Any]:
    """Return a plan as plain JSON data (validate it with plinth_planspec)."""
    # y-down from here on, like the plan
    d = Drawing(
        [Seg(s.x0, -s.y0, s.x1, -s.y1) for s in drawing.segs],
        [Arc(a.cx, -a.cy, a.r, (-a.end) % 360, (-a.start) % 360) for a in drawing.arcs],
        [Label(lb.x, -lb.y, lb.text, lb.height) for lb in drawing.labels],
        list(drawing.warnings),
    )
    walls: list[_Wall] = []
    for theta, segs in _direction_groups(d.segs):
        walls += _walls_in_direction(theta, [_project(theta, s) for s in segs], d.arcs)
    warnings = list(d.warnings)
    if not walls:
        warnings.append("No walls found: no pairs of parallel lines 7 to 50 cm apart.")
    _join(walls)
    _classify(walls)
    rooms = _rooms(walls, d.labels)

    xs = [p[0] for w in walls for p in (w.p0, w.p1)] or [0.0]
    ys = [p[1] for w in walls for p in (w.p0, w.p1)] or [0.0]
    ox, oy = min(xs), min(ys)

    def pt(p: tuple[float, float]) -> list[float]:
        return [round(p[0] - ox, 3), round(p[1] - oy, 3)]

    out_walls = []
    counts = {"door": 0, "window": 0, "opening": 0}
    for i, w in enumerate(sorted(walls, key=lambda w: (round(w.p0[1], 2), round(w.p0[0], 2))), start=1):
        ops = []
        for k, op in enumerate(sorted(w.openings, key=lambda o: o.t0), start=1):
            t0, t1 = max(op.t0, w.t0), min(op.t1, w.t1)
            if t1 - t0 < 0.3:
                continue
            o: dict[str, Any] = {
                "id": f"w{i}_{op.kind[0]}{k}",
                "type": op.kind,
                "offset": round(t0 - w.t0, 3),
                "width": round(t1 - t0, 3),
            }
            if op.kind == "door":
                o["hinge"] = (
                    "start" if op.hinge_t is not None and abs(op.hinge_t - t0) <= abs(op.hinge_t - t1) else "end"
                )
                # the plan's "left" looking from start to end is the -normal side in y-down space
                o["swing"] = "left" if op.swing_sign < 0 else "right"
                if t1 - t0 > 1.3:
                    o["leaves"] = 2
            counts[op.kind] += 1
            ops.append(o)
        out_walls.append(
            {
                "id": f"w{i}",
                "start": pt(w.p0),
                "end": pt(w.p1),
                "thickness": round(w.thick, 3),
                "kind": w.kind,
                "openings": ops,
            }
        )
    out_rooms = []
    unnamed = 0
    for j, (poly, rname, rtype) in enumerate(rooms, start=1):
        if not rname:
            unnamed += 1
            rname = f"Room {unnamed}"
        ring = list(poly.simplify(0.005).exterior.coords)[:-1]
        out_rooms.append({"id": f"r{j}", "name": rname, "type": rtype, "polygon": [pt(p) for p in ring]})
    if unnamed:
        warnings.append(f"{unnamed} room(s) had no name in the drawing; they are called Room 1, Room 2 and so on.")
    if not d.arcs and counts["door"] == 0 and walls:
        warnings.append("No door swings found; gaps in walls came in as plain openings.")

    return {
        "schema_version": "1.0",
        "name": name[:120] or "Imported plan",
        "units": "m",
        "levels": [{"id": "GF", "name": "Ground floor", "elevation": 0, "walls": out_walls, "rooms": out_rooms}],
        "meta": {
            "source": {
                "walls": len(out_walls),
                "rooms": len(out_rooms),
                **{f"{k}s": v for k, v in counts.items()},
                "warnings": warnings,
            }
        },
    }
