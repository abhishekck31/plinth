"""Stands in for ``python -m plinth_builder`` in API tests: same CLI, instant output."""

import json
import sys
from pathlib import Path

args = sys.argv[1:]
plan = json.loads(Path(args[0]).read_text())
out = Path(args[args.index("--out") + 1])
if plan.get("name") == "explode":
    print("Traceback: something broke inside the builder", file=sys.stderr)
    sys.exit(1)
out.mkdir(parents=True, exist_ok=True)
print("[ 50.0%] level Ground", file=sys.stderr)
(out / "model.glb").write_bytes(b"glTF\x02\x00\x00\x00" + b"\x00" * 64)
manifest = {
    "name": plan["name"],
    "levels": [{"id": lv["id"], "name": lv["name"]} for lv in plan["levels"]],
    "rooms": [],
    "bounds": {},
    "spawn": {},
    "stats": {"triangles": 12, "furniture": "--no-furniture" not in args},
}
(out / "manifest.json").write_text(json.dumps(manifest))
print("[100.0%] done", file=sys.stderr)
