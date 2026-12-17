"""Draw a small house the way CAD users do: wall outlines, door arcs, glazing lines, room names."""

from __future__ import annotations

import itertools
import math

from shapely.geometry import LineString, MultiPolygon, Polygon, box
from shapely.ops import unary_union

# centre lines in metres, y up (as CAD stores it); 10 x 8 house, one partition at x = 5
EXT, INT = 0.23, 0.115
WALLS = [
    ((0, 0), (10, 0), EXT),
    ((10, 0), (10, 8), EXT),
    ((10, 8), (0, 8), EXT),
    ((0, 8), (0, 0), EXT),
    ((5, 0), (5, 8), INT),
]
# (wall index, start of gap along the wall, width, kind)
OPENINGS = [
    (0, 1.5, 1.0, "door"),  # front door, bottom wall
    (4, 3.0, 0.9, "door"),  # door in the partition
    (3, 3.0, 1.5, "window"),  # window in the left wall (runs top to bottom)
    (1, 5.0, 1.2, "window"),
]
LABELS = [(2.5, 4.0, "LIVING ROOM", 0.25), (7.5, 4.0, "BEDROOM", 0.25), (7.5, 3.4, "12'0\" X 14'0\"", 0.15)]


def _unit(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy)
    return dx / n, dy / n


def drawing_lines():
    """Return (segments, arcs, labels) in metres."""
    polys = []
    for a, b, t in WALLS:
        ux, uy = _unit(a, b)
        line = LineString([(a[0] - ux * t / 2, a[1] - uy * t / 2), (b[0] + ux * t / 2, b[1] + uy * t / 2)])
        polys.append(line.buffer(t / 2, cap_style="flat"))
    body = unary_union(polys)
    cuts, extra, arcs = [], [], []
    for wi, at, w, kind in OPENINGS:
        a, b, t = WALLS[wi]
        ux, uy = _unit(a, b)
        nx, ny = -uy, ux
        p0 = (a[0] + ux * at, a[1] + uy * at)
        p1 = (a[0] + ux * (at + w), a[1] + uy * (at + w))
        cut = Polygon(
            [
                (p0[0] + nx * t, p0[1] + ny * t),
                (p1[0] + nx * t, p1[1] + ny * t),
                (p1[0] - nx * t, p1[1] - ny * t),
                (p0[0] - nx * t, p0[1] - ny * t),
            ]
        )
        cuts.append(cut)
        if kind == "window":
            for f in (-t / 2, -t / 6, t / 6, t / 2):
                extra.append(((p0[0] + nx * f, p0[1] + ny * f), (p1[0] + nx * f, p1[1] + ny * f)))
        else:
            # hinge at the gap's start, on the +n face; leaf drawn open at 90 degrees towards +n
            hx, hy = p0[0] + nx * t / 2, p0[1] + ny * t / 2
            extra.append(((hx, hy), (hx + nx * w, hy + ny * w)))
            a_wall = math.degrees(math.atan2(uy, ux))
            a_leaf = math.degrees(math.atan2(ny, nx))
            arcs.append((hx, hy, w, a_wall % 360, a_leaf % 360))
    outline = body.difference(unary_union(cuts))
    segs = []
    geoms = outline.geoms if isinstance(outline, MultiPolygon) else [outline]
    for g in geoms:
        for ring in [g.exterior, *g.interiors]:
            c = list(ring.coords)
            segs += list(itertools.pairwise(c))
    segs += extra
    # a bit of noise a real drawing has: a dimension-like text and a stray short line
    segs.append(((12, 0), (12, 0.02)))
    _ = box  # keep import for readers
    return segs, arcs, LABELS


def write_dxf(path, unit_scale=1000):
    """unit_scale: drawing units per metre (1000 = millimetres)."""
    import ezdxf

    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4 if unit_scale == 1000 else 6
    msp = doc.modelspace()
    segs, arcs, labels = drawing_lines()
    k = unit_scale
    for (x0, y0), (x1, y1) in segs:
        msp.add_line((x0 * k, y0 * k), (x1 * k, y1 * k), dxfattribs={"layer": "WALLS"})
    for cx, cy, r, a0, a1 in arcs:
        msp.add_arc((cx * k, cy * k), r * k, a0, a1, dxfattribs={"layer": "DOORS"})
    for x, y, text, h in labels:
        msp.add_text(text, height=h * k, dxfattribs={"layer": "TEXT", "insert": (x * k, y * k)})
    # furniture on its own layer is ignored, even though it is two parallel lines 20 cm apart
    msp.add_line((6 * k, 6 * k), (8 * k, 6 * k), dxfattribs={"layer": "FURNITURE"})
    msp.add_line((6 * k, 6.2 * k), (8 * k, 6.2 * k), dxfattribs={"layer": "FURNITURE"})
    doc.saveas(path)


def write_pdf(path, scale=100):
    """A one-page vector PDF of the same drawing at 1:scale."""
    pt = 1 / (0.0254 / 72) / scale  # points per metre on paper
    ox, oy = 60, 60
    segs, arcs, labels = drawing_lines()
    ops = ["0.5 w"]
    for (x0, y0), (x1, y1) in segs:
        ops.append(f"{ox + x0 * pt:.3f} {oy + y0 * pt:.3f} m {ox + x1 * pt:.3f} {oy + y1 * pt:.3f} l S")
    for cx, cy, r, a0, a1 in arcs:
        # a quarter arc as one cubic bezier
        sweep = (a1 - a0) % 360
        t0, t1 = math.radians(a0), math.radians(a0 + sweep)
        kk = 4 / 3 * math.tan((t1 - t0) / 4)
        p0 = (cx + r * math.cos(t0), cy + r * math.sin(t0))
        p3 = (cx + r * math.cos(t1), cy + r * math.sin(t1))
        p1 = (p0[0] - kk * r * math.sin(t0), p0[1] + kk * r * math.cos(t0))
        p2 = (p3[0] + kk * r * math.sin(t1), p3[1] - kk * r * math.cos(t1))
        f = lambda p: f"{ox + p[0] * pt:.3f} {oy + p[1] * pt:.3f}"  # noqa: E731
        ops.append(f"{f(p0)} m {f(p1)} {f(p2)} {f(p3)} c S")
    for x, y, text, h in labels:
        size = max(4, h * pt)
        ops.append(
            f"BT /F1 {size:.1f} Tf {ox + x * pt - len(text) * size * 0.25:.2f} {oy + y * pt:.2f} Td ({text.replace(chr(34), '')}) Tj ET"
        )
    stream = "\n".join(ops).encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offs = []
    for i, o in enumerate(objs, start=1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for o in offs:
        out += f"{o:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))
