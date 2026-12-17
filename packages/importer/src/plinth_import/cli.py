"""plinth-import: a DXF or vector PDF floor plan in, a Plinth plan out."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from plinth_planspec.validate import validate_data

from .api import ImportError_, import_file


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="plinth-import", description=__doc__)
    ap.add_argument("drawing", type=Path, help=".dxf or vector .pdf")
    ap.add_argument("--out", type=Path, help="where to write the plan JSON (default: print it)")
    ap.add_argument("--scale", type=float, help="PDF drawing scale, e.g. 100 for 1:100 (default: work it out)")
    ap.add_argument("--units", choices=["mm", "cm", "m", "in", "ft"], help="DXF drawing units, if the file is wrong")
    ap.add_argument("--page", type=int, default=1, help="PDF page, from 1")
    ap.add_argument("--name", help="plan name (default: from the file name)")
    a = ap.parse_args(argv)
    try:
        plan = import_file(a.drawing, scale=a.scale, units=a.units, page=a.page - 1, name=a.name)
    except ImportError_ as e:
        print(f"plinth-import: {e}", file=sys.stderr)
        return 2
    _, report = validate_data(plan)
    src = plan["meta"]["source"]
    print(
        f"{src['walls']} walls, {src['doors']} doors, {src['windows']} windows, {src['openings']} openings, "
        f"{src['rooms']} rooms; scale {src['scale']}",
        file=sys.stderr,
    )
    for w in src["warnings"]:
        print(f"  note: {w}", file=sys.stderr)
    for i in report.issues:
        print(f"  {i.severity}: {i.message}", file=sys.stderr)
    text = json.dumps(plan, indent=2)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
