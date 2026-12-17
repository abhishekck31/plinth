"""DXF and vector-PDF readers. Each returns a Drawing in the file's own units plus a unit hint."""

from __future__ import annotations

import itertools
import math
import re
from pathlib import Path

from .drawing import Arc, Drawing, Label, Seg, arc_from_points

# Layers that hold annotation, furniture or hatching, never walls.
SKIP_LAYER = re.compile(r"dim|furn|hatch|grid|axis|centre|center|tile|pattern|defpoints|title|border", re.I)

INSUNITS_M = {1: 0.0254, 2: 0.3048, 4: 0.001, 5: 0.01, 6: 1.0, 14: 0.1}


# ---------- DXF ----------


def read_dxf(path: Path) -> tuple[Drawing, float | None]:
    """Return the drawing and the metres per drawing unit from the header, if it says."""
    import ezdxf
    from ezdxf import recover

    try:
        doc = ezdxf.readfile(str(path))
    except ezdxf.DXFStructureError:
        doc, _ = recover.readfile(str(path))
    d = Drawing()
    skipped: set[str] = set()

    def visit(e, depth: int = 0) -> None:
        layer = e.dxf.get("layer", "0") if e.dxf.hasattr("layer") else "0"
        if SKIP_LAYER.search(layer):
            skipped.add(layer)
            return
        t = e.dxftype()
        if t == "LINE":
            s, en = e.dxf.start, e.dxf.end
            d.segs.append(Seg(s.x, s.y, en.x, en.y))
        elif t in ("LWPOLYLINE", "POLYLINE"):
            for v in e.virtual_entities():
                visit(v, depth)
        elif t == "ARC":
            c = e.dxf.center
            d.arcs.append(Arc(c.x, c.y, e.dxf.radius, e.dxf.start_angle % 360, e.dxf.end_angle % 360))
        elif t in ("TEXT", "MTEXT"):
            text = e.plain_text() if t == "MTEXT" else e.dxf.text
            p = e.dxf.insert
            h = e.dxf.get("char_height" if t == "MTEXT" else "height", 0.0) or 0.0
            if text and text.strip():
                d.labels.append(Label(p.x, p.y, " ".join(text.split()), h))
        elif t == "INSERT" and depth < 6:
            try:
                for v in e.virtual_entities():
                    visit(v, depth + 1)
            except Exception:
                d.warnings.append(f"Skipped a block ({e.dxf.name}) that could not be read.")

    for e in doc.modelspace():
        visit(e)
    if skipped:
        d.warnings.append("Ignored layers: " + ", ".join(sorted(skipped)[:12]) + ".")
    units = doc.header.get("$INSUNITS", 0)
    return d, INSUNITS_M.get(int(units))


# ---------- PDF ----------

PT_M = 0.0254 / 72  # one PDF point in metres at 1:1


def read_pdf(path: Path, page: int = 0) -> Drawing:
    """Lines, rectangles and curves from one page's vector content, in points."""
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTChar, LTCurve, LTLine, LTRect, LTTextContainer, LTTextLine

    d = Drawing()
    pages = list(extract_pages(str(path), page_numbers=[page]))
    if not pages:
        d.warnings.append("The PDF has no such page.")
        return d

    def walk(obj) -> None:
        if isinstance(obj, LTLine):
            (x0, y0), (x1, y1) = obj.pts[0], obj.pts[-1]
            d.segs.append(Seg(x0, y0, x1, y1))
        elif isinstance(obj, LTRect):
            x0, y0, x1, y1 = obj.bbox
            d.segs += [Seg(x0, y0, x1, y0), Seg(x1, y0, x1, y1), Seg(x1, y1, x0, y1), Seg(x0, y1, x0, y0)]
        elif isinstance(obj, LTCurve):
            pts = _curve_points(obj)
            if len(pts) >= 3 and not _straight(pts):
                arc = arc_from_points(pts)
                if arc is not None and _round(pts, arc):
                    d.arcs.append(arc)
                    return
            for a, b in itertools.pairwise(pts):
                d.segs.append(Seg(a[0], a[1], b[0], b[1]))
        elif isinstance(obj, LTTextLine):
            text = obj.get_text().strip()
            if text:
                x0, y0, x1, y1 = obj.bbox
                h = max((c.size for c in obj if isinstance(c, LTChar)), default=y1 - y0)
                d.labels.append(Label((x0 + x1) / 2, (y0 + y1) / 2, " ".join(text.split()), h))
            return
        if isinstance(obj, LTTextContainer) or hasattr(obj, "__iter__"):
            for child in obj:
                walk(child)

    walk(pages[0])
    if not d.segs:
        d.warnings.append("This PDF page has no vector lines; it is probably a scan. Use the trace editor instead.")
    return d


def _curve_points(obj) -> list[tuple[float, float]]:
    """Points along a PDF path, with its Bezier curves sampled (pdfminer keeps only their end points)."""
    path = getattr(obj, "original_path", None)
    if not path:
        return [tuple(p) for p in obj.pts]
    pts: list[tuple[float, float]] = []
    for op, *args in path:
        if op in ("m", "l"):
            pts.append(args[0])
        elif op == "c" and pts:
            p0 = pts[-1]
            p1, p2, p3 = args[0], args[1], args[2]
            for i in range(1, 9):
                t = i / 8
                a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t**2, t**3
                pts.append(
                    (a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1])
                )
        elif op == "h" and pts:
            pts.append(pts[0])
    return pts


def _straight(pts: list[tuple[float, float]]) -> bool:
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    length = math.hypot(x1 - x0, y1 - y0) or 1e-9
    return all(abs((x1 - x0) * (y0 - y) - (x0 - x) * (y1 - y0)) / length < 0.01 * length for x, y in pts)


def _round(pts: list[tuple[float, float]], arc: Arc) -> bool:
    return all(abs(math.hypot(x - arc.cx, y - arc.cy) - arc.r) <= 0.06 * arc.r for x, y in pts)


# ---------- scale ----------

STANDARD_SCALES = (20, 25, 50, 75, 100, 125, 150, 200, 250)


def _pair_distances(d: Drawing) -> list[tuple[float, float]]:
    """(distance, shared length) for nearly parallel, overlapping line pairs, in drawing units."""
    out = []
    segs = [s for s in d.segs if s.length > 0]
    buckets: dict[int, list[tuple[float, float, float, float]]] = {}
    for s in segs:
        th = math.atan2(s.y1 - s.y0, s.x1 - s.x0) % math.pi
        ux, uy = math.cos(th), math.sin(th)
        a, b = s.x0 * ux + s.y0 * uy, s.x1 * ux + s.y1 * uy
        off = (s.x0 + s.x1) / 2 * -uy + (s.y0 + s.y1) / 2 * ux
        buckets.setdefault(round(math.degrees(th)) % 180, []).append((off, min(a, b), max(a, b), s.length))
    for lines in buckets.values():
        lines.sort()
        for i, (o1, a1, b1, l1) in enumerate(lines):
            for o2, a2, b2, l2 in lines[i + 1 : i + 12]:
                dd = o2 - o1
                if dd <= 0:
                    continue
                shared = min(b1, b2) - max(a1, a2)
                if shared > 0.5 * min(l1, l2):
                    out.append((dd, shared))
    return out


def infer_scale(d: Drawing, candidates: list[float]) -> float:
    """Of the candidate metres-per-unit factors, pick the one that makes typical wall pairs about 23 cm thick."""
    pairs = _pair_distances(d)
    if not pairs:
        return candidates[0]

    def score(k: float) -> float:
        tot = 0.0
        for dd, shared in pairs:
            m = dd * k
            if 0.07 <= m <= 0.5:
                # lengths stay in drawing units so no candidate is favoured for making walls longer
                tot += shared * math.exp(-(math.log(m / 0.23) ** 2) / (2 * 0.3**2))
        return tot

    return max(candidates, key=score)


def pdf_scale(d: Drawing, scale: float | None) -> tuple[float, str]:
    """Metres per PDF point, and how it was chosen."""
    if scale:
        return PT_M * scale, f"1:{scale:g} as given"
    k = infer_scale(d, [PT_M * s for s in STANDARD_SCALES])
    return k, f"1:{round(k / PT_M):g}, worked out from the wall thickness"
