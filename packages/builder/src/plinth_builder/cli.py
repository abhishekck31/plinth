"""``plinth-build plan.json --out dir``: build model.glb + manifest.json."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from plinth_planspec import validate_data

from .build import BuildError, BuildOptions, build
from .palette import preset_names


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="plinth-build", description="Build an interactive 3D model (.glb) from a Plinth plan."
    )
    ap.add_argument("plan", type=Path, help="plan JSON file")
    ap.add_argument("--out", type=Path, required=True, help="output directory")
    ap.add_argument("--no-furniture", action="store_true", help="skip furniture")
    ap.add_argument(
        "--draco", action="store_true", help="Draco-compress meshes (smaller, needs a Draco decoder in the viewer)"
    )
    ap.add_argument("--no-compress", action="store_true", help="skip the lossless meshopt geometry compression")
    ap.add_argument("--texture-size", type=int, default=512, choices=[256, 512, 1024])
    ap.add_argument("--preset", choices=["warm-modern", *preset_names()], help="override the plan's style preset")
    ap.add_argument(
        "--lighting",
        choices=["baked", "live"],
        default="baked",
        help="baked: bake soft, bounced light into lightmaps on the CPU (slower, photoreal); live: viewer lights only",
    )
    ap.add_argument("--quality", choices=["draft", "standard", "high"], default="standard", help="bake quality")
    ap.add_argument("--json", action="store_true", help="print the manifest as JSON")
    args = ap.parse_args(argv)

    try:
        data = json.loads(args.plan.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"plinth-build: cannot read plan: {e}", file=sys.stderr)
        return 2
    plan, report = validate_data(data)
    if plan is None or not report.ok:
        for i in report.errors:
            print(f"error {i.code} {i.path}: {i.message}", file=sys.stderr)
        return 1

    def progress(msg: str, frac: float) -> None:
        if not args.json:
            print(f"[{frac * 100:5.1f}%] {msg}", file=sys.stderr)

    opts = BuildOptions(
        furniture=not args.no_furniture,
        draco=args.draco,
        compress=not args.no_compress,
        texture_size=args.texture_size,
        preset=args.preset,
        lighting=args.lighting,
        quality=args.quality,
    )
    try:
        res = build(plan, args.out, opts, progress)
    except BuildError as e:
        print(f"plinth-build: {e}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(res.manifest_data, indent=2))
    else:
        s = res.manifest_data["stats"]
        print(
            f"wrote {res.glb} ({s['glb_bytes'] / 1e6:.2f} MB, {s['triangles']:,} triangles, {s['furniture_items']} furniture items) in {s['build_seconds']} s"
        )
        for w in res.warnings:
            print(f"warning {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
