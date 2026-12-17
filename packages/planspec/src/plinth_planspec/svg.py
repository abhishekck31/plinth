"""Render a level as a clean architectural SVG (thumbnails, share cards, docs)."""

from __future__ import annotations

import math
from html import escape

from . import geometry as g
from .models import OpeningType, Plan, RoomType
from .units import resolve

ROOM_FILL: dict[str, str] = {
    RoomType.BATHROOM: "#e6eef0",
    RoomType.TOILET: "#e6eef0",
    RoomType.BALCONY: "#eef0e6",
    RoomType.TERRACE: "#eef0e6",
    RoomType.KITCHEN: "#f3ece2",
    RoomType.UTILITY: "#f0ece6",
    RoomType.PARKING: "#ececec",
}
DEFAULT_FILL = "#f7f3ec"
INK = "#1d1b18"


def _f(v: float) -> str:
    return f"{v:.3f}".rstrip("0").rstrip(".")


def render_svg(
    plan: Plan, level_id: str | None = None, *, width: int = 640, labels: bool = True, pad: float = 0.6
) -> str:
    """Return a standalone SVG string for one level (the first level by default)."""
    rp = resolve(plan)
    lv = rp.levels[0] if level_id is None else rp.level(level_id)
    pts = [p for w in lv.walls for p in (w.start, w.end)] + [p for r in lv.rooms for p in r.polygon]
    if not pts:
        pts = [(0.0, 0.0), (5.0, 5.0)]
    x0, y0, x1, y1 = g.bbox(pts)
    x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
    vw, vh = x1 - x0, y1 - y0
    height = max(1, round(width * vh / vw))
    out: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{_f(x0)} {_f(y0)} {_f(vw)} {_f(vh)}" '
        f'width="{width}" height="{height}" role="img" aria-label="{escape(plan.name)}: {escape(lv.name)}">',
        f'<rect x="{_f(x0)}" y="{_f(y0)}" width="{_f(vw)}" height="{_f(vh)}" fill="#fbf9f5"/>',
    ]
    for r in lv.rooms:
        points = " ".join(f"{_f(p[0])},{_f(p[1])}" for p in r.polygon)
        out.append(f'<polygon points="{points}" fill="{ROOM_FILL.get(r.type, DEFAULT_FILL)}" stroke="none"/>')
    joins = g.wall_joins(lv.walls)
    for w in lv.walls:
        if g.wall_length(w) < 1e-6:
            continue
        j = joins[w.id]
        d = g.wall_dir(w)
        n = g.left_normal(d)
        h = w.thickness / 2
        fill = "#8a847b" if w.kind == "parapet" else INK
        segs: list[tuple[float, float]] = []
        cursor = -j.start
        total = g.wall_length(w) + j.end
        for o in sorted(w.openings, key=lambda o: o.offset):
            segs.append((cursor, o.offset))
            cursor = o.offset + o.width
        segs.append((cursor, total))
        for s0, s1 in segs:
            if s1 - s0 < 1e-4:
                continue
            p0 = g.add(w.start, g.mul(d, s0))
            p1 = g.add(w.start, g.mul(d, s1))
            quad = [g.add(p0, g.mul(n, h)), g.add(p1, g.mul(n, h)), g.add(p1, g.mul(n, -h)), g.add(p0, g.mul(n, -h))]
            out.append(f'<polygon points="{" ".join(f"{_f(p[0])},{_f(p[1])}" for p in quad)}" fill="{fill}"/>')
        for o in w.openings:
            p0 = g.add(w.start, g.mul(d, o.offset))
            p1 = g.add(w.start, g.mul(d, o.offset + o.width))
            sw = _f(max(0.015, w.thickness * 0.12))
            if o.type == OpeningType.WINDOW:
                for k in (-0.5, 0.0, 0.5):
                    q0, q1 = g.add(p0, g.mul(n, h * k)), g.add(p1, g.mul(n, h * k))
                    out.append(
                        f'<line x1="{_f(q0[0])}" y1="{_f(q0[1])}" x2="{_f(q1[0])}" y2="{_f(q1[1])}" stroke="{INK}" stroke-width="{sw}"/>'
                    )
            elif o.type == OpeningType.DOOR:
                leaf_w = o.width / o.leaves
                sign = 1 if o.swing == "left" else -1
                hinges = [(p0, 1)] if o.hinge == "start" else [(p1, -1)]
                if o.leaves == 2:
                    hinges = [(p0, 1), (p1, -1)]
                for hp, along in hinges:
                    hp2 = g.add(hp, g.mul(n, sign * h))
                    tip = g.add(hp2, g.mul(n, sign * leaf_w))
                    arc_end = g.add(hp2, g.mul(d, along * leaf_w))
                    sweep = 1 if (sign * along) < 0 else 0
                    out.append(
                        f'<line x1="{_f(hp2[0])}" y1="{_f(hp2[1])}" x2="{_f(tip[0])}" y2="{_f(tip[1])}" stroke="{INK}" stroke-width="{sw}"/>'
                    )
                    out.append(
                        f'<path d="M {_f(tip[0])} {_f(tip[1])} A {_f(leaf_w)} {_f(leaf_w)} 0 0 {sweep} {_f(arc_end[0])} {_f(arc_end[1])}" '
                        f'fill="none" stroke="{INK}" stroke-width="{_f(float(sw) * 0.6)}" stroke-dasharray="{_f(leaf_w / 12)}"/>'
                    )
            elif o.type == OpeningType.SLIDING_DOOR:
                for k in (-0.25, 0.25):
                    q0, q1 = g.add(p0, g.mul(n, h * k)), g.add(p1, g.mul(n, h * k))
                    out.append(
                        f'<line x1="{_f(q0[0])}" y1="{_f(q0[1])}" x2="{_f(q1[0])}" y2="{_f(q1[1])}" stroke="{INK}" stroke-width="{sw}"/>'
                    )
    for c in lv.columns:
        cw, cd = c.size
        out.append(
            f'<rect x="{_f(c.center[0] - cw / 2)}" y="{_f(c.center[1] - cd / 2)}" width="{_f(cw)}" height="{_f(cd)}" fill="{INK}"/>'
        )
    for s in lv.stairs:
        d = g.unit(g.sub(s.end, s.start))
        n = g.left_normal(d)
        length = g.dist(s.start, s.end)
        steps = s.steps or max(1, round(abs(s.z_end - s.z_start) / 0.17))
        if abs(s.z_end - s.z_start) < 1e-3:
            steps = 0
        hw = s.width / 2
        quad = [
            g.add(s.start, g.mul(n, hw)),
            g.add(s.end, g.mul(n, hw)),
            g.add(s.end, g.mul(n, -hw)),
            g.add(s.start, g.mul(n, -hw)),
        ]
        out.append(
            f'<polygon points="{" ".join(f"{_f(p[0])},{_f(p[1])}" for p in quad)}" fill="#e9e4da" stroke="{INK}" stroke-width="0.02"/>'
        )
        for i in range(1, steps):
            p = g.add(s.start, g.mul(d, length * i / steps))
            a, b = g.add(p, g.mul(n, hw)), g.add(p, g.mul(n, -hw))
            out.append(
                f'<line x1="{_f(a[0])}" y1="{_f(a[1])}" x2="{_f(b[0])}" y2="{_f(b[1])}" stroke="{INK}" stroke-width="0.012"/>'
            )
    if labels:
        span = max(vw, vh)
        fs = max(0.12, min(0.32, span / 45))
        for r in lv.rooms:
            p = g.polygon_label_point(r.polygon)
            room_span = math.sqrt(g.area(r.polygon))
            size = min(fs, room_span / 5)
            out.append(
                f'<text x="{_f(p[0])}" y="{_f(p[1])}" font-family="Inter, system-ui, sans-serif" font-size="{_f(size)}" '
                f'text-anchor="middle" dominant-baseline="middle" fill="#4a453e" letter-spacing="0.02">{escape(r.name.upper())}</text>'
            )
    out.append("</svg>")
    return "\n".join(out)
