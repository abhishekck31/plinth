"""Small, dependency-free 2D geometry used by validation, summaries and the builder."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .models import Point, Room, Wall

EPS = 1e-6


# --------------------------------------------------------------------- vectors
def sub(a: Point, b: Point) -> Point:
    return (a[0] - b[0], a[1] - b[1])


def add(a: Point, b: Point) -> Point:
    return (a[0] + b[0], a[1] + b[1])


def mul(a: Point, k: float) -> Point:
    return (a[0] * k, a[1] * k)


def dot(a: Point, b: Point) -> float:
    return a[0] * b[0] + a[1] * b[1]


def cross(a: Point, b: Point) -> float:
    return a[0] * b[1] - a[1] * b[0]


def length(a: Point) -> float:
    return math.hypot(a[0], a[1])


def dist(a: Point, b: Point) -> float:
    return length(sub(a, b))


def unit(a: Point) -> Point:
    n = length(a)
    return (0.0, 0.0) if n < EPS else (a[0] / n, a[1] / n)


def left_normal(d: Point) -> Point:
    """Normal to the left of direction ``d`` as seen on the page (y grows down)."""
    return (d[1], -d[0])


# -------------------------------------------------------------------- polygons
def signed_area(poly: Sequence[Point]) -> float:
    s = 0.0
    for i, a in enumerate(poly):
        b = poly[(i + 1) % len(poly)]
        s += a[0] * b[1] - b[0] * a[1]
    return s / 2


def area(poly: Sequence[Point]) -> float:
    return abs(signed_area(poly))


def centroid(poly: Sequence[Point]) -> Point:
    a = signed_area(poly)
    if abs(a) < EPS:
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        return (sum(xs) / len(xs), sum(ys) / len(ys))
    cx = cy = 0.0
    for i, p in enumerate(poly):
        q = poly[(i + 1) % len(poly)]
        f = p[0] * q[1] - q[0] * p[1]
        cx += (p[0] + q[0]) * f
        cy += (p[1] + q[1]) * f
    return (cx / (6 * a), cy / (6 * a))


def bbox(points: Sequence[Point]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def point_in_polygon(p: Point, poly: Sequence[Point]) -> bool:
    inside = False
    x, y = p
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            t = (y - y1) / (y2 - y1)
            if x < x1 + t * (x2 - x1):
                inside = not inside
    return inside


def segments_cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    """True when segments ab and cd properly intersect (touching ends do not count)."""
    d1 = cross(sub(b, a), sub(c, a))
    d2 = cross(sub(b, a), sub(d, a))
    d3 = cross(sub(d, c), sub(a, c))
    d4 = cross(sub(d, c), sub(b, c))
    return (d1 * d2 < -EPS) and (d3 * d4 < -EPS)


def is_simple(poly: Sequence[Point]) -> bool:
    n = len(poly)
    edges = [(poly[i], poly[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            if abs(i - j) == 1 or (i == 0 and j == n - 1):
                continue
            if segments_cross(*edges[i], *edges[j]):
                return False
    return True


def polygon_label_point(poly: Sequence[Point]) -> Point:
    """A point well inside the polygon for labels (centroid, nudged inside for L-shapes)."""
    c = centroid(poly)
    if point_in_polygon(c, poly):
        return c
    x0, y0, x1, y1 = bbox(poly)
    best, best_d = c, -1.0
    steps = 24
    for i in range(1, steps):
        for j in range(1, steps):
            p = (x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * j / steps)
            if not point_in_polygon(p, poly):
                continue
            d = min(_dist_to_segment(p, poly[k], poly[(k + 1) % len(poly)]) for k in range(len(poly)))
            if d > best_d:
                best, best_d = p, d
    return best


def _dist_to_segment(p: Point, a: Point, b: Point) -> float:
    ab = sub(b, a)
    t = 0.0 if dot(ab, ab) < EPS else max(0.0, min(1.0, dot(sub(p, a), ab) / dot(ab, ab)))
    return dist(p, add(a, mul(ab, t)))


# ----------------------------------------------------------------------- walls
def wall_length(w: Wall) -> float:
    return dist(w.start, w.end)


def wall_dir(w: Wall) -> Point:
    return unit(sub(w.end, w.start))


def point_on_wall(w: Wall, s: float) -> Point:
    return add(w.start, mul(wall_dir(w), s))


@dataclass(frozen=True)
class WallJoin:
    """How far to move each end of a wall: positive extends, negative trims."""

    start: float = 0.0
    end: float = 0.0


def wall_joins(walls: Sequence[Wall], tol: float = 1e-3) -> dict[str, WallJoin]:
    """Clean up corners and T-junctions for walls drawn on centre lines.

    Walls whose centre-line ends meet at a point are adjusted so their solids
    neither overlap nor leave a notch: at an L corner the thicker wall runs
    through the corner and the other stops at its face; at a T junction the
    stem stops at the face of the wall it meets. Walls whose ends do not touch
    another centre line (for example walls traced from the outer faces of a
    drawing) are left exactly as drawn.
    """
    adj: dict[str, list[float]] = {w.id: [0.0, 0.0] for w in walls}
    ends: list[tuple[Wall, int, Point]] = []
    for w in walls:
        if wall_length(w) < EPS:
            continue
        ends.append((w, 0, w.start))
        ends.append((w, 1, w.end))

    clusters: list[tuple[Point, list[tuple[Wall, int]]]] = []
    for w, which, p in ends:
        for cp, members in clusters:
            if dist(cp, p) <= tol:
                members.append((w, which))
                break
        else:
            clusters.append((p, [(w, which)]))

    for p, members in clusters:
        # Walls that pass through p (p lies strictly inside their centre line).
        hosts = [
            w
            for w in walls
            if all(w.id != m.id for m, _ in members)
            and wall_length(w) > EPS
            and _dist_to_segment(p, w.start, w.end) <= tol
            and dist(p, w.start) > tol
            and dist(p, w.end) > tol
        ]
        if hosts:
            host_t = max(h.thickness for h in hosts)
            for w, which in members:
                adj[w.id][which] -= host_t / 2
            continue
        if len(members) < 2:
            continue

        def away(w: Wall, which: int) -> Point:
            d = wall_dir(w)
            return d if which == 0 else mul(d, -1)

        primary, p_which = max(members, key=lambda m: (m[0].thickness, wall_length(m[0])))
        p_dir = away(primary, p_which)
        through = [m for m in members if m[0].id != primary.id and dot(away(*m), p_dir) < -0.999]
        others = [m for m in members if m[0].id != primary.id and m not in through]
        if not others:
            continue
        for w, which in others:
            s = abs(cross(away(w, which), p_dir))
            adj[w.id][which] -= primary.thickness / 2 / max(s, 0.35)
        if not through:
            extend = max(w.thickness for w, _ in others) / 2
            adj[primary.id][p_which] += extend
    return {k: WallJoin(v[0], v[1]) for k, v in adj.items()}


def wall_outside_side(w: Wall, rooms: Sequence[Room]) -> str | None:
    """Which side of a wall faces the outdoors: 'left', 'right' or None (both indoors or both out).

    A side counts as indoors when a point just past the wall face lies inside a room
    that is not open to the sky.
    """
    if wall_length(w) < EPS:
        return None
    n = left_normal(wall_dir(w))
    off = w.thickness / 2 + max(0.05, w.thickness * 0.25)
    indoor_rooms = [r for r in rooms if r.type not in ("balcony", "terrace", "parking")]
    samples = (0.2, 0.5, 0.8)

    def indoor(sign: float) -> bool:
        hits = 0
        for t in samples:
            p = add(point_on_wall(w, wall_length(w) * t), mul(n, off * sign))
            if any(point_in_polygon(p, r.polygon) for r in indoor_rooms):
                hits += 1
        return hits >= 2

    left_in, right_in = indoor(1), indoor(-1)
    if left_in and not right_in:
        return "right"
    if right_in and not left_in:
        return "left"
    return None
