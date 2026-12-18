"""Plan JSON -> optimised glTF binary (``model.glb``) + ``manifest.json``.

The whole build runs headless inside ``bpy`` (Blender as a Python module).
It is CPU only and deterministic: the same plan always produces the same
model, which keeps caching and tests simple.

Scene layout in the exported glTF (three.js reads custom props as
``userData``)::

    Plinth                      plinth_kind=root
      L:<level id>              plinth_kind=level, plinth_level=<id>, translated to elevation
        walls / frames / glass / doors / columns / stairs / floors
        ceilings                plinth_kind=ceiling (the viewer hides these outside walk mode)
        F:<room id>             plinth_kind=furniture, plinth_room=<id>
      site                      plinth_kind=site
      boundary                  plinth_kind=boundary (compound wall and hedges at the plot edge)
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from plinth_planspec import Plan, resolve, validate
from plinth_planspec import geometry as g
from plinth_planspec.models import Level, RoomType

from . import __version__, grounds
from .architecture import LevelBatches, build_ceiling, build_columns, build_floor, build_stair, build_walls
from .details import build_details, downlights, draw_downlights
from .furniture import catalog
from .furniture.kit import Kit
from .furniture.layout import furnish
from .mesh import MeshBatch
from .palette import palette_for
from .textures import generate

OUTDOOR = {RoomType.BALCONY, RoomType.TERRACE, RoomType.PARKING}


@dataclass
class BuildOptions:
    furniture: bool = True
    draco: bool = False
    compress: bool = True  # lossless meshopt geometry compression (EXT_meshopt_compression)
    texture_size: int = 512
    photo_assets: bool = True  # use the photographed CC0 kit when its files are present
    details: bool = True  # skirting, curtains, switches and downlights
    preset: str | None = None  # overrides plan.style.preset
    lighting: str = "baked"  # "baked" (Cycles lightmaps on the CPU) or "live" (viewer lights only)
    quality: str = "standard"  # bake quality: draft, standard, high
    sun: tuple[float, float] = (235.0, 40.0)  # azimuth (degrees clockwise from plan up), elevation


@dataclass
class BuildResult:
    glb: Path
    manifest: Path
    manifest_data: dict[str, Any]
    warnings: list[str] = field(default_factory=list)


class BuildError(RuntimeError):
    pass


Progress = Callable[[str, float], None]


def build(
    plan: Plan, out_dir: Path, options: BuildOptions | None = None, progress: Progress | None = None
) -> BuildResult:
    """Build ``model.glb`` and ``manifest.json`` into ``out_dir``."""
    from . import scene  # imports bpy; keep the module importable without it

    opts = options or BuildOptions()
    say = progress or (lambda _msg, _frac: None)
    t0 = time.perf_counter()

    report = validate(plan)
    if not report.ok:
        first = "; ".join(f"{i.code}: {i.message}" for i in report.errors[:5])
        raise BuildError(f"plan has errors: {first}")
    warnings = [f"{i.code}: {i.message}" for i in report.warnings]

    out_dir.mkdir(parents=True, exist_ok=True)
    rp = resolve(plan)
    preset = opts.preset or rp.style.preset.value
    pal = palette_for(preset, rp.style.model_dump(exclude={"preset"}))
    say("textures", 0.05)
    textures = generate(pal, opts.texture_size)

    scene.reset()
    mats = scene.Materials(pal, textures, photo_size=opts.texture_size, photo=opts.photo_assets)
    kit = Kit(opts.texture_size) if opts.photo_assets else None
    root = scene.new_empty("Plinth", extras={"plinth_kind": "root", "plinth_version": __version__})

    groups: dict[str, list[Any]] = {}
    room_lights: list[Any] = []
    fixtures: list[tuple[float, float, float]] = []
    rooms_out: list[dict[str, Any]] = []
    levels_out: list[dict[str, Any]] = []
    furniture_count = 0
    n = len(rp.levels)
    for li, lv in enumerate(rp.levels):
        say(f"level {lv.name}", 0.1 + 0.7 * li / n)
        lvl_obj = scene.new_empty(f"L:{lv.id}", root, lv.elevation, {"plinth_kind": "level", "plinth_level": lv.id})
        tag = {"plinth_level": lv.id}
        height = lv.height or 3.0
        slab = lv.slab or 0.15

        lb = LevelBatches(
            *(MeshBatch(f"{lv.id}.{k}") for k in ("walls", "frames", "glass", "doors", "columns", "stairs"))
        )
        build_walls(lv, lb)
        build_columns(lv, lb.columns)
        for s in lv.stairs:
            build_stair(s, lb.stairs)

        floors = MeshBatch(f"{lv.id}.floors")
        ceilings = MeshBatch(f"{lv.id}.ceilings")
        above = [u for u in rp.levels if u.elevation > lv.elevation + 0.5]
        for r in lv.rooms:
            build_floor(r, slab, floors)
            outdoor = r.type in OUTDOOR
            covered = _covered(r.polygon, lv, above)
            if r.ceiling and not (outdoor and not covered):
                build_ceiling(r, height, slab, roof=not covered, batch=ceilings)
        trims = MeshBatch(f"{lv.id}.details")
        if opts.details:
            build_details(lv, OUTDOOR, height, trims)
            spots = downlights(lv, OUTDOOR)
            draw_downlights(spots, height, ceilings)
            fixtures += [(x, -y, lv.elevation + height - 0.012) for (x, y), _r in spots]

        made: list[Any] = []
        for key, batch in (
            ("walls", lb.walls), ("frames", lb.frames), ("glass", lb.glass), ("doors", lb.doors),
            ("columns", lb.columns), ("stairs", lb.stairs), ("floors", floors), ("details", trims),
        ):  # fmt: skip
            made.append(scene.batch_to_object(batch, mats, lvl_obj, {**tag, "plinth_kind": key}))
        made.append(scene.batch_to_object(ceilings, mats, lvl_obj, {**tag, "plinth_kind": "ceiling"}))
        for r in lv.rooms:
            if r.type not in OUTDOOR and r.ceiling:
                room_lights.append(_room_light(r, lv, height))

        if opts.furniture:
            for r in lv.rooms:
                fb = MeshBatch(f"F:{r.id}")
                ftag = {**tag, "plinth_kind": "furniture", "plinth_room": r.id}
                wanted = (
                    [(f.type, f.position, f.rotation, f.size, f.variant) for f in r.furniture]
                    if r.furniture is not None
                    else [(p.kind, p.position, p.rotation, p.size, p.variant) for p in furnish(r, lv)]
                )
                for kind, pos, rot, size, variant in wanted:
                    objs = kit.place(fb, kind, pos, rot, size, variant, lvl_obj, ftag, height) if kit else None
                    if objs is not None:
                        made.extend(objs)
                        furniture_count += 1
                    elif catalog.place(fb, kind, pos, rot, size, variant):
                        furniture_count += 1
                    elif r.furniture is not None:
                        warnings.append(f"unknown_furniture: '{kind}' in room {r.id} was skipped")
                made.append(scene.batch_to_object(fb, mats, lvl_obj, ftag, rounding=scene.EDGE_RADIUS))
        # Furniture gets its own lightmap: scanned pieces unwrap into hundreds of small islands,
        # which, packed with the rooms, left the walls and floors a small corner of the atlas.
        baked_objs = [o for o in made if o is not None and o.get("plinth_kind") != "glass"]
        groups[lv.id] = [o for o in baked_objs if o.get("plinth_kind") != "furniture"]
        groups[f"{lv.id}-furniture"] = [o for o in baked_objs if o.get("plinth_kind") == "furniture"]

        for r in lv.rooms:
            rooms_out.append(_room_entry(r, lv))
        levels_out.append(
            {
                "id": lv.id,
                "name": lv.name,
                "elevation": round(lv.elevation, 4),
                "height": round(height, 4),
                "rooms": [r.id for r in lv.rooms],
            }
        )

    bounds = _bounds(rp)
    if rp.site.ground and rp.site.ground_finish != "none":
        site = MeshBatch("site")
        m = rp.site.margin
        lowest = min(lv.elevation for lv in rp.levels) - max(lv.slab or 0.15 for lv in rp.levels)
        x0, y0, x1, y1 = bounds["plan"]
        site.abox(
            x0 - m,
            x1 + m,
            y0 - m,
            y1 + m,
            lowest - 0.1,
            lowest - 0.02,
            {"*": "slab", "z+": f"ground_{rp.site.ground_finish}"},
        )
        site_obj = scene.batch_to_object(site, mats, root, {"plinth_kind": "site"})
        if site_obj is not None:
            groups["site"] = [site_obj]
        if rp.site.boundary == "wall" and m >= grounds.MIN_MARGIN:
            edges = grounds.plot_edges(bounds["plan"], m)
            gaps = grounds.gates(rp, bounds["plan"], edges)
            wall = MeshBatch("boundary")
            grounds.boundary_wall(wall, edges, gaps, lowest - 0.02, rp.site.boundary_height)
            grounds.hedges(wall, edges, gaps, bounds["plan"], lowest - 0.02)
            wall_obj = scene.batch_to_object(wall, mats, root, {"plinth_kind": "boundary"}, rounding=grounds.ROUNDING)
            if wall_obj is not None:
                groups.setdefault("site", []).append(wall_obj)

    baked = None
    if opts.lighting == "baked" and groups:
        from . import lighting

        bake_say = lambda msg, f: say(msg, 0.3 + 0.5 * f)  # noqa: E731
        baked = lighting.bake(groups, room_lights, opts.quality, opts.sun, bake_say, fixtures=fixtures)

    sky_obj = None
    if opts.photo_assets:
        from . import sky

        sky_obj = sky.view_object(opts.sun[0], root)

    say("export", 0.85)
    draco = opts.draco and scene.draco_available()
    if opts.draco and not draco:
        warnings.append("draco_unavailable: this Blender build has no Draco library; exported without compression")
    glb = out_dir / "model.glb"
    scene.export_glb(glb, draco)
    tris = scene.count_triangles()
    lighting_out: dict[str, Any] = {"mode": "live"}
    if baked is not None:
        from .glb import attach_lightmaps

        attach_lightmaps(
            glb,
            [(lm.group, lm.objects, lm.jpeg, lm.scale) for lm in baked.lightmaps],
        )
        lighting_out = {
            "mode": "baked",
            "quality": baked.quality,
            "sun": baked.sun,
            "bake_seconds": baked.seconds,
            "exposure": baked.exposure,
            "lightmaps": [{"group": lm.group, "size": lm.size, "scale": lm.scale} for lm in baked.lightmaps],
        }
    compression = None
    if opts.compress and not draco:
        from . import meshopt

        if meshopt.compress(glb) is not None:
            compression = "meshopt"
        elif not meshopt.available():
            warnings.append("meshopt_unavailable: meshoptimizer library not found; exported without compression")

    manifest = {
        "format": "plinth-manifest",
        "version": 1,
        "builder": __version__,
        "name": rp.name,
        "units": "m",
        "display_units": plan.units.value,
        "axes": "glTF: x = plan x, y = up, z = plan y (down the page), metres",
        "levels": levels_out,
        "rooms": rooms_out,
        "bounds": bounds,
        "spawn": _spawn(rp),
        "stairs": [
            {
                "id": st.id,
                "level": lv.id,
                "start": [round(st.start[0], 3), round(lv.elevation + st.z_start, 3), round(st.start[1], 3)],
                "end": [round(st.end[0], 3), round(lv.elevation + st.z_end, 3), round(st.end[1], 3)],
                "width": round(st.width, 3),
            }
            for lv in rp.levels
            for st in lv.stairs
        ],
        "lighting": lighting_out,
        "assets": _asset_credits(opts, sky_obj is not None),
        "stats": {
            "triangles": tris,
            "furniture_items": furniture_count,
            "glb_bytes": glb.stat().st_size,
            "compression": compression,
            "build_seconds": round(time.perf_counter() - t0, 2),
            "preset": preset,
        },
        "warnings": warnings,
    }
    man = out_dir / "manifest.json"
    scene.dump_json(man, manifest)
    say("done", 1.0)
    return BuildResult(glb, man, manifest, warnings)


def _asset_credits(opts: BuildOptions, has_sky: bool) -> dict[str, Any]:
    """Which photographed CC0 assets went into the model, with their authors."""
    from . import assets

    used = (
        opts.photo_assets
        and assets.enabled()
        and any(assets.texture(name) is not None for name in assets.lock().get("textures", {}))
    )
    return {
        "photo": bool(used),
        "sky": "green_point_park" if has_sky else None,
        "credits": assets.credits() if used else [],
    }


def _room_light(r: Any, lv: Level, height: float) -> Any:
    """A soft ceiling light over most of the room, in Blender coordinates (y up the page)."""
    from .lighting import RoomLight

    cx, cy = g.polygon_label_point(r.polygon)
    x0, y0, x1, y1 = g.bbox(r.polygon)
    area = g.area(r.polygon)
    w, d = (x1 - x0) * 0.55, (y1 - y0) * 0.55
    return RoomLight((cx, -cy, lv.elevation + height - 0.06), (w, d), area)


def _covered(poly: list[tuple[float, float]], lv: Level, above: list[Level]) -> bool:
    c = g.polygon_label_point(poly)
    return any(any(g.point_in_polygon(c, r.polygon) for r in u.rooms) for u in above)


def _room_entry(r: Any, lv: Level) -> dict[str, Any]:
    cx, cy = g.polygon_label_point(r.polygon)
    x0, y0, x1, y1 = g.bbox(r.polygon)
    return {
        "id": r.id,
        "name": r.name,
        "type": r.type.value,
        "level": lv.id,
        "area_m2": round(g.area(r.polygon), 2),
        "label": [round(cx, 3), round(lv.elevation, 3), round(cy, 3)],
        "bbox": [round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3)],
    }


def _bounds(rp: Plan) -> dict[str, Any]:
    xs: list[float] = []
    ys: list[float] = []
    for lv in rp.levels:
        for w in lv.walls:
            xs += [w.start[0], w.end[0]]
            ys += [w.start[1], w.end[1]]
        for r in lv.rooms:
            xs += [p[0] for p in r.polygon]
            ys += [p[1] for p in r.polygon]
    if not xs:
        xs, ys = [0.0, 1.0], [0.0, 1.0]
    zmin = min(lv.elevation - (lv.slab or 0.15) for lv in rp.levels)
    zmax = max(lv.elevation + (lv.height or 3.0) + (lv.slab or 0.15) for lv in rp.levels)
    return {
        "plan": [round(min(xs), 3), round(min(ys), 3), round(max(xs), 3), round(max(ys), 3)],
        "min": [round(min(xs), 3), round(zmin, 3), round(min(ys), 3)],
        "max": [round(max(xs), 3), round(zmax, 3), round(max(ys), 3)],
    }


def _spawn(rp: Plan) -> dict[str, Any]:
    """Where walk mode starts: the biggest living-type room of the lowest level, facing its long axis."""
    lv = min(rp.levels, key=lambda v: v.elevation)
    prefer = (RoomType.LIVING, RoomType.FOYER, RoomType.DINING)
    rooms = sorted(lv.rooms, key=lambda r: (r.type not in prefer, -g.area(r.polygon)))
    if not rooms:
        return {"level": lv.id, "position": [0.0, lv.elevation + 1.6, 0.0], "yaw": 0.0}
    r = rooms[0]
    cx, cy = g.polygon_label_point(r.polygon)
    x0, y0, x1, y1 = g.bbox(r.polygon)
    yaw = 0.0 if (y1 - y0) >= (x1 - x0) else 90.0
    return {
        "level": lv.id,
        "room": r.id,
        "position": [round(cx, 3), round(lv.elevation + 1.6, 3), round(cy, 3)],
        "yaw": yaw,
    }
