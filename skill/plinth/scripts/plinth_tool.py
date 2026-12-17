#!/usr/bin/env python3
"""Plinth helper for Claude skills and scripts. Standard library only.

Commands
  quickplan  spec.json -o plan.json        Draft a one-storey plan from a list of rooms laid out in rows.
  validate   plan.json [--api URL]         Check a plan (locally if plinth_planspec is installed, else via the API).
  summary    plan.json                     Print rooms, areas and openings per floor.
  build      plan.json -o out/             Build model.glb + manifest.json locally (needs plinth-build / Blender's bpy).
  publish    plan.json --api URL ...       Upload to a Plinth server, build, and print the share link.
  status     --api URL --project ID        Show the latest build and share link of a project.

The API token comes from --token or the PLINTH_TOKEN environment variable (create one under
Settings > API tokens). It is sent only to the --api server.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------- helpers


def die(msg: str, code: int = 1) -> None:
    print(f"plinth: {msg}", file=sys.stderr)
    raise SystemExit(code)


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        die(f"cannot read {path}: {e}", 2)


class Api:
    def __init__(self, base: str, token: str | None) -> None:
        if not base.startswith(("http://", "https://")):
            die("--api must be an http(s) URL, e.g. http://localhost:8080")
        self.base = base.rstrip("/")
        self.token = token

    def call(self, method: str, path: str, body: Any = None, auth: bool = True) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Accept", "application/json")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if auth:
            if not self.token:
                die("this command needs an API token: pass --token or set PLINTH_TOKEN")
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")
            try:
                d = json.loads(detail).get("detail", detail)
                detail = d if isinstance(d, str) else json.dumps(d)[:600]
            except json.JSONDecodeError:
                detail = detail[:600]
            die(f"{method} {path} failed with {e.code}: {detail}")
        except urllib.error.URLError as e:
            die(f"cannot reach {self.base}: {e.reason}")


def local_validate(data: Any) -> dict[str, Any] | None:
    try:
        from plinth_planspec import validate_data  # type: ignore[import-not-found]
    except ImportError:
        return None
    _, report = validate_data(data)
    return report.to_dict()


def print_report(rep: dict[str, Any]) -> bool:
    issues = rep.get("issues", [])
    for i in issues:
        where = f" ({i['element_id']})" if i.get("element_id") else ""
        print(f"{i['severity']:7} {i['code']}{where}: {i['message']}")
    errors = sum(1 for i in issues if i["severity"] == "error")
    warnings = len(issues) - errors
    print(f"{'OK' if errors == 0 else 'NOT OK'}: {errors} error(s), {warnings} warning(s)")
    return errors == 0


# ---------------------------------------------------------------------------- quickplan

ROOM_TYPES = {
    "living", "dining", "kitchen", "bedroom", "master_bedroom", "kids_bedroom", "bathroom", "toilet", "study",
    "balcony", "utility", "foyer", "corridor", "pooja", "store", "staircase", "parking", "terrace", "other",
}  # fmt: skip
WET = {"bathroom", "toilet", "utility"}


def quickplan(spec: dict[str, Any]) -> dict[str, Any]:
    """Lay rooms out in rows, front (bottom of the page) to back.

    spec = {"name": "...", "units": "ft"|"m", "rows": [{"depth": 12, "rooms": [{"name": "Living", "type": "living",
    "width": 16}, ...]}, ...], "front_door": "Living"}.  Rows are stacked from the back (top of the page) to the
    front. A row narrower than the widest row has its last room stretched so the outline stays rectangular.
    Interior doors go on the wall shared with the next row toward the front; the front door goes on the
    named room's front wall. It is a starting draft: refine it in the editor.
    """
    units = spec.get("units", "ft")
    if units not in ("ft", "m"):
        die("units must be 'ft' or 'm'")
    ft = units == "ft"
    ext_t, int_t = (0.75, 0.375) if ft else (0.23, 0.115)
    door_w, main_w, win_w = (3.0, 3.5, 4.0) if ft else (0.9, 1.05, 1.2)
    sill, head = (3.0, 7.0) if ft else (0.9, 2.1)
    rows = spec.get("rows") or die("spec needs a 'rows' list")
    width = max(sum(float(r["width"]) for r in row["rooms"]) for row in rows)
    depth = sum(float(row["depth"]) for row in rows)
    front = spec.get("front_door") or rows[-1]["rooms"][0]["name"]

    walls: list[dict[str, Any]] = []
    rooms: list[dict[str, Any]] = []
    counter = {"n": 0}

    def wid(prefix: str) -> str:
        counter["n"] += 1
        return f"{prefix}{counter['n']}"

    def add_wall(a: tuple[float, float], b: tuple[float, float], kind: str) -> dict[str, Any]:
        w = {"id": wid("w"), "start": [round(a[0], 3), round(a[1], 3)], "end": [round(b[0], 3), round(b[1], 3)],
             "thickness": ext_t if kind == "exterior" else int_t, "kind": kind, "openings": []}  # fmt: skip
        walls.append(w)
        return w

    def add_opening(w: dict[str, Any], centre_along: float, kind: str, width: float) -> None:
        length = abs(w["end"][0] - w["start"][0]) + abs(w["end"][1] - w["start"][1])
        width = min(width, max(length - 2 * ext_t, 0.5))
        off = max(ext_t, min(centre_along - width / 2, length - width - ext_t))
        o: dict[str, Any] = {"id": wid("o"), "type": kind, "offset": round(off, 3), "width": round(width, 3)}
        if kind == "window":
            o.update(sill=sill, head=head)
        w["openings"].append(o)

    # Horizontal lines y_0 (back) .. y_n (front); split exterior walls per room so each room gets windows.
    ys = [0.0]
    for row in rows:
        ys.append(ys[-1] + float(row["depth"]))

    xs_rows: list[list[float]] = []
    names: list[list[str]] = []
    for ri, row in enumerate(rows):
        y0, y1 = ys[ri], ys[ri + 1]
        xs = [0.0]
        for r in row["rooms"]:
            xs.append(xs[-1] + float(r["width"]))
        xs[-1] = width
        xs_rows.append(xs)
        names.append([r["name"] for r in row["rooms"]])
        for ci, r in enumerate(row["rooms"]):
            x0, x1 = xs[ci], xs[ci + 1]
            rtype = r.get("type", "other")
            if rtype not in ROOM_TYPES:
                die(f"room {r.get('name')!r}: unknown type {rtype!r}; use one of {sorted(ROOM_TYPES)}")
            small = 0.6 if rtype in WET else 1.0
            rooms.append({"id": wid("r"), "name": r["name"], "type": rtype,
                          "polygon": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]})  # fmt: skip
            # side walls: exterior at the ends of a row (with a window), interior between rooms
            if ci == 0:
                add_opening(add_wall((x0, y0), (x0, y1), "exterior"), (y1 - y0) / 2, "window", win_w * small)
            else:
                add_wall((x0, y0), (x0, y1), "interior")
            if ci == len(row["rooms"]) - 1:
                add_opening(add_wall((x1, y0), (x1, y1), "exterior"), (y1 - y0) / 2, "window", win_w * small)
            if ri == 0:  # back of the house
                add_opening(add_wall((x0, y0), (x1, y0), "exterior"), (x1 - x0) / 2, "window", win_w * small)
            if ri == len(rows) - 1:  # front of the house: the front door, windows elsewhere
                w = add_wall((x0, y1), (x1, y1), "exterior")
                if r["name"] == front:
                    add_opening(w, (x1 - x0) / 2, "door", main_w)
                else:
                    add_opening(w, (x1 - x0) / 2, "window", win_w * small)

    # Walls between rows, split wherever a room on either side starts or ends, so every
    # stretch has one room on each side. Give each room one door into the row next to it.
    has_door: set[str] = set()
    for ri in range(len(rows) - 1):
        y = ys[ri + 1]
        a, b = xs_rows[ri], xs_rows[ri + 1]
        cuts = sorted(set(a) | set(b))
        for x0, x1 in itertools.pairwise(cuts):
            if x1 - x0 < 1e-6:
                continue
            mid = (x0 + x1) / 2
            back = names[ri][max(i for i in range(len(a) - 1) if a[i] <= mid)]
            fore = names[ri + 1][max(i for i in range(len(b) - 1) if b[i] <= mid)]
            w = add_wall((x0, y), (x1, y), "interior")
            room_fits = (x1 - x0) >= door_w + 2 * int_t
            if room_fits and (back not in has_door or fore not in has_door):
                add_opening(w, min((x1 - x0) / 2, door_w / 2 + 2 * int_t), "door", door_w)
                has_door.update((back, fore))

    return {
        "schema_version": "1.0",
        "name": spec.get("name", "Draft plan"),
        "units": units,
        "style": {"preset": spec.get("preset", "warm-modern")},
        "site": {"ground": True, "ground_finish": "grass", "margin": 12 if ft else 4},
        "levels": [{"id": "GF", "name": "Ground floor", "elevation": 0, "walls": walls, "rooms": rooms}],
        "meta": {"source": "plinth quickplan draft", "footprint": [width, depth]},
    }


# ---------------------------------------------------------------------------- commands


def cmd_quickplan(a: argparse.Namespace) -> None:
    plan = quickplan(load_json(a.spec))
    a.out.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    rep = local_validate(plan)
    n_rooms = len(plan["levels"][0]["rooms"])
    w, d = plan["meta"]["footprint"]
    print(f"wrote {a.out}: {n_rooms} rooms, footprint {w:g} x {d:g} {plan['units']}")
    if rep is not None:
        print_report(rep)


def cmd_validate(a: argparse.Namespace) -> None:
    data = load_json(a.plan)
    rep = None if a.api else local_validate(data)
    if rep is None:
        if not a.api:
            die("plinth_planspec is not installed; pass --api URL to validate on a Plinth server")
        rep = Api(a.api, None).call("POST", "/api/plans/validate", data, auth=False)
    raise SystemExit(0 if print_report(rep) else 1)


def cmd_summary(a: argparse.Namespace) -> None:
    data = load_json(a.plan)
    try:
        from plinth_planspec import Plan, summarize  # type: ignore[import-not-found]
    except ImportError:
        die("summary needs plinth_planspec (pip install -e packages/planspec)")
    print(json.dumps(summarize(Plan.model_validate(data)), indent=2))


def cmd_build(a: argparse.Namespace) -> None:
    exe = shutil.which("plinth-build")
    cmd = [exe] if exe else [sys.executable, "-m", "plinth_builder.cli"]
    cmd += [str(a.plan), "--out", str(a.out)]
    if a.no_furniture:
        cmd.append("--no-furniture")
    if a.preset:
        cmd += ["--preset", a.preset]
    r = subprocess.run(cmd, check=False)
    if r.returncode:
        die(
            "local build failed (is plinth-builder installed with Blender's bpy? see docs/self-hosting.md)",
            r.returncode,
        )


def wait_build(api: Api, pid: str, build_id: str, timeout: float) -> dict[str, Any]:
    t0, last = time.time(), ""
    while time.time() - t0 < timeout:
        b = api.call("GET", f"/api/builds/{build_id}")
        stage = f"{b['status']} {b.get('stage') or ''} {round((b.get('progress') or 0) * 100)}%"
        if stage != last:
            print(f"  build: {stage}", file=sys.stderr)
            last = stage
        if b["status"] in ("succeeded", "failed"):
            return b
        time.sleep(1.5)
    die(f"build {build_id} did not finish in {timeout:.0f} s; check it later with: status --project {pid}")
    raise AssertionError


def cmd_publish(a: argparse.Namespace) -> None:
    api = Api(a.api, a.token or os.environ.get("PLINTH_TOKEN"))
    plan = load_json(a.plan)
    if a.project:
        pid = a.project
        api.call("PUT", f"/api/projects/{pid}/plan", {"plan": plan, "message": a.message or "Updated by Plinth skill"})
    else:
        name = a.name or plan.get("name") or a.plan.stem
        p = api.call("POST", "/api/projects", {"name": name, "client_name": a.client, "plan": plan})
        pid = p["id"]
        print(f"created project {name!r} ({pid})", file=sys.stderr)
    opts: dict[str, Any] = {"furniture": not a.no_furniture}
    if a.preset:
        opts["preset"] = a.preset
    b = api.call("POST", f"/api/projects/{pid}/builds", opts)
    b = wait_build(api, pid, b["id"], a.timeout)
    if b["status"] != "succeeded":
        die(f"build failed: {b.get('error')}")
    share = api.call("GET", f"/api/projects/{pid}/share")
    if a.share and not share["enabled"]:
        share = api.call("POST", f"/api/projects/{pid}/share?enabled=true&rotate=false")
    out = {
        "project_id": pid,
        "build_id": b["id"],
        "stats": b.get("stats"),
        "share_enabled": share["enabled"],
        "share_url": share["url"] if share["enabled"] else None,
        "editor_url": f"{(a.web or api.base).rstrip('/')}/p/{pid}/plan",
    }
    print(json.dumps(out, indent=2))


def cmd_status(a: argparse.Namespace) -> None:
    api = Api(a.api, a.token or os.environ.get("PLINTH_TOKEN"))
    builds = api.call("GET", f"/api/projects/{a.project}/builds")
    share = api.call("GET", f"/api/projects/{a.project}/share")
    print(json.dumps({"latest_build": builds[0] if builds else None, "share": share}, indent=2, default=str))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(
        prog="plinth_tool", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("quickplan", help="draft a plan from rows of rooms")
    s.add_argument("spec", type=Path)
    s.add_argument("-o", "--out", type=Path, required=True)
    s.set_defaults(fn=cmd_quickplan)

    s = sub.add_parser("validate", help="check a plan")
    s.add_argument("plan", type=Path)
    s.add_argument("--api")
    s.set_defaults(fn=cmd_validate)

    s = sub.add_parser("summary", help="rooms and areas per floor")
    s.add_argument("plan", type=Path)
    s.set_defaults(fn=cmd_summary)

    s = sub.add_parser("build", help="build model.glb locally")
    s.add_argument("plan", type=Path)
    s.add_argument("-o", "--out", type=Path, required=True)
    s.add_argument("--no-furniture", action="store_true")
    s.add_argument("--preset", choices=["warm-modern", "minimal", "earthy", "monochrome"])
    s.set_defaults(fn=cmd_build)

    s = sub.add_parser("publish", help="upload, build and share on a Plinth server")
    s.add_argument("plan", type=Path)
    s.add_argument("--api", required=True, help="Plinth server, e.g. http://localhost:8080")
    s.add_argument("--token")
    s.add_argument("--project", help="update this project instead of creating one")
    s.add_argument("--name")
    s.add_argument("--client", help="client name shown on the share page")
    s.add_argument("--message", help="version note")
    s.add_argument("--web", help="web app address when it differs from --api (for the editor link)")
    s.add_argument("--no-furniture", action="store_true")
    s.add_argument("--preset", choices=["warm-modern", "minimal", "earthy", "monochrome"])
    s.add_argument("--share", action="store_true", help="turn the public share link on")
    s.add_argument("--timeout", type=float, default=600)
    s.set_defaults(fn=cmd_publish)

    s = sub.add_parser("status", help="latest build and share link")
    s.add_argument("--api", required=True)
    s.add_argument("--token")
    s.add_argument("--project", required=True)
    s.set_defaults(fn=cmd_status)

    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
