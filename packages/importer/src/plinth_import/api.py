"""One call from a file to plan data."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from .readers import INSUNITS_M, infer_scale, pdf_scale, read_dxf, read_pdf
from .recognize import recognize

KINDS = {".dxf": "dxf", ".pdf": "pdf"}


class ImportError_(ValueError):
    """The file can't be turned into a plan (wrong kind, no vector lines, unreadable)."""


def import_file(
    path: Path, *, scale: float | None = None, units: str | None = None, page: int = 0, name: str | None = None
) -> dict[str, Any]:
    """Read a .dxf or vector .pdf and return plan data (plain JSON, not yet validated).

    ``scale`` is the drawing scale of a PDF (100 for 1:100). ``units`` overrides a
    DXF's units: mm, cm, m, in or ft.
    """
    kind = KINDS.get(path.suffix.lower())
    if kind is None:
        raise ImportError_("Plinth can read .dxf and .pdf plans. Save the drawing as one of those.")
    if kind == "dxf":
        raw, header = read_dxf(path)
        given = {"mm": 0.001, "cm": 0.01, "m": 1.0, "in": 0.0254, "ft": 0.3048}.get(units or "")
        if given:
            k, how = given, f"{units} as given"
        elif header:
            k, how = header, "from the drawing's units"
        else:
            k = infer_scale(raw, sorted(set(INSUNITS_M.values())))
            how = "worked out from the wall thickness (the drawing does not say)"
    else:
        raw = read_pdf(path, page)
        k, how = pdf_scale(raw, scale)
    if not raw.segs:
        raise ImportError_(raw.warnings[-1] if raw.warnings else "No lines found in the drawing.")
    plan = recognize(raw.scaled(k), name=name or path.stem.replace("_", " ").replace("-", " ").strip().title())
    src = plan["meta"]["source"]
    src.update({"kind": kind, "file": path.name, "scale": how})
    if not plan["levels"][0]["walls"]:
        raise ImportError_("No walls found. Walls need to be drawn as two parallel lines, 7 to 50 cm apart.")
    return plan


def import_bytes(data: bytes, filename: str, **kw: Any) -> dict[str, Any]:
    suffix = Path(filename).suffix.lower()
    with tempfile.TemporaryDirectory(prefix="plinth-import-") as tmp:
        p = Path(tmp) / f"upload{suffix}"
        p.write_bytes(data)
        kw.setdefault("name", Path(filename).stem.replace("_", " ").replace("-", " ").strip().title())
        return import_file(p, **kw)
