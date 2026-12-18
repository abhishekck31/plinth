"""Photographed CC0 furniture models, fitted to the sizes the layout asks for.

Each catalog kind can map to a scanned or hand-modelled Poly Haven model (see
``assets/assets.lock.json``). A model is imported once, joined, decimated to a
triangle budget, turned so its front faces the item's front and set on the
floor. Every placement then gets its own copy of the mesh (lightmaps need
unique UVs), stretched to the requested width and depth *piecewise*: the
middle of the model stretches and the outer parts (arms, legs, end panels)
keep their shape. Height scales uniformly, within limits, so seats stay at a
believable height.

When a model's files are missing the caller falls back to the parametric
furniture in ``catalog.py``, so builds still work offline.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import bpy
import numpy as np
from mathutils import Matrix

from .. import assets
from ..mesh import MeshBatch
from . import catalog

MAX_TRIS = 8000


@dataclass(frozen=True)
class Model:
    name: str
    yaw: float = 0.0  # degrees to turn the model so its front faces Blender -Y
    part: str | None = None  # use only the sub-object whose name ends with this
    core: float = 0.5  # middle fraction of width/depth that stretches
    z_limits: tuple[float, float] = (0.85, 1.15)
    max_tris: int = MAX_TRIS


# Catalog kind -> model. Kinds not listed stay parametric (beds, wardrobes,
# kitchens and bathrooms are drawn in catalog.py with photographed materials).
MODELS: dict[str, Model] = {
    "armchair": Model("modern_arm_chair_01"),
    "lounge_chair": Model("mid_century_lounge_chair"),
    "coffee_table": Model("modern_coffee_table_01", yaw=90.0, z_limits=(0.8, 1.25)),
    "side_table": Model("side_table_01", z_limits=(0.8, 1.25)),
    "nightstand": Model("side_table_01", z_limits=(0.8, 1.25)),
    "chair": Model("dining_chair_02", max_tris=3500),
    "bookshelf": Model("wooden_display_shelves_01", yaw=-90.0, z_limits=(0.9, 1.25)),
}

PILLOWS = Model("throw_pillows_01", max_tris=3000)
POT = Model("planter_pot_clay", max_tris=2000)
PLANT = Model("calathea_orbifolia_01", part="_a", max_tris=3500)
VASE = Model("ceramic_vase_01", max_tris=1500)
CABINET = Model("modern_wooden_cabinet", core=0.6, max_tris=8000)
PENDANT = Model("modern_ceiling_lamp_01", max_tris=4000)


@dataclass
class _Template:
    mesh: bpy.types.Mesh
    size: tuple[float, float, float]  # width (x), depth (y), height (z) in metres


class Kit:
    """Loads models lazily and places fitted copies of them."""

    def __init__(self, texture_size: int = 512) -> None:
        self.texture_size = texture_size
        self._templates: dict[tuple[str, str | None], _Template | None] = {}
        self.used: set[str] = set()
        self._n = 0

    # ------------------------------------------------------------ loading
    def template(self, m: Model) -> _Template | None:
        key = (m.name, m.part)
        if key not in self._templates:
            files = assets.model(m.name)
            self._templates[key] = self._load(m, files["gltf"]) if files else None
        return self._templates[key]

    def _load(self, m: Model, gltf: Path) -> _Template | None:
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(gltf))
        new = [o for o in bpy.data.objects if o not in before]
        meshes = [o for o in new if o.type == "MESH" and (m.part is None or o.name.endswith(m.part))]
        if not meshes:
            for o in new:
                bpy.data.objects.remove(o, do_unlink=True)
            return None
        dg = bpy.context.evaluated_depsgraph_get()
        parts = []
        for o in meshes:
            me = bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
            me.transform(o.matrix_world)
            parts.append(me)
        for o in new:
            bpy.data.objects.remove(o, do_unlink=True)
        mesh = _join(parts, f"kit_{m.name}{m.part or ''}")
        mesh = _decimate(mesh, m.max_tris)
        mesh.transform(Matrix.Rotation(math.radians(m.yaw), 4, "Z"))
        co = _coords(mesh)
        lo, hi = co.min(axis=0), co.max(axis=0)
        mesh.transform(Matrix.Translation((-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2])))
        for mat in mesh.materials:
            self._shrink_images(mat)
        size = (float(hi[0] - lo[0]), float(hi[1] - lo[1]), float(hi[2] - lo[2]))
        self.used.add(m.name)
        return _Template(mesh, size)

    def _shrink_images(self, mat: bpy.types.Material | None) -> None:
        if mat is None or mat.node_tree is None:
            return
        for n in mat.node_tree.nodes:
            img = getattr(n, "image", None)
            if img is None or img.get("plinth_kit"):
                continue
            w, h = img.size
            if w > self.texture_size or h > self.texture_size:
                img.scale(min(w, self.texture_size), min(h, self.texture_size))
            img.pack()
            img["plinth_kit"] = True

    # ------------------------------------------------------------ placing
    def add(
        self,
        m: Model,
        position: tuple[float, float],
        rotation: float,
        size: tuple[float, float, float] | None,
        parent: Any,
        extras: dict[str, Any],
        z0: float = 0.0,
        local: tuple[float, float] = (0.0, 0.0),
        stretch: bool = True,
    ) -> Any:
        """Place one fitted copy. ``local`` offsets it in the item's frame (x right, y front)."""
        t = self.template(m)
        if t is None:
            return None
        me = t.mesh.copy()
        co = _coords(me)
        if size is not None:
            w, d, h = size
            sz = float(np.clip(h / t.size[2], *m.z_limits)) if t.size[2] > 0 else 1.0
            if stretch:
                co[:, 0] = _fit_axis(co[:, 0], t.size[0], w, m.core)
                co[:, 1] = _fit_axis(co[:, 1], t.size[1], d, m.core)
                co[:, 2] *= sz
            else:
                s = min(w / t.size[0], d / t.size[1], h / t.size[2])
                co *= s
        co[:, 0] += local[0]
        co[:, 1] -= local[1]  # item front (+y) is Blender -y in the model
        co[:, 2] += z0
        me.vertices.foreach_set("co", co.ravel())
        me.update()
        x, y = position
        me.transform(Matrix.Translation((x, -y, 0.0)) @ Matrix.Rotation(-math.radians(rotation), 4, "Z"))
        self._n += 1
        ob = bpy.data.objects.new(f"{extras.get('plinth_room', 'F')}.{m.name}.{self._n}", me)
        bpy.context.scene.collection.objects.link(ob)
        ob.parent = parent
        for k, v in extras.items():
            ob[k] = v
        return ob

    def place(
        self,
        batch: MeshBatch,
        kind: str,
        position: tuple[float, float],
        rotation: float,
        size: tuple[float, float, float] | None,
        variant: str | None,
        parent: Any,
        extras: dict[str, Any],
        ceiling: float = 3.0,
    ) -> list[Any] | None:
        """Place a kit version of ``kind``; returns the new objects, or None to use the catalog."""
        w, d, h = size or catalog.DEFAULT_SIZE.get(kind, (1.0, 1.0, 1.0))
        made: list[Any] = []

        def add(m: Model, sz: tuple[float, float, float] | None, **kw: Any) -> bool:
            ob = self.add(m, position, rotation, sz, parent, extras, **kw)
            if ob is not None:
                made.append(ob)
            return ob is not None

        if kind in MODELS:
            if not add(MODELS[kind], (w, d, h)):
                return None
            if kind == "nightstand":
                catalog.place_part(batch, "table_lamp", position, rotation, (w, d, h))
            return made
        if kind == "sofa":
            if self.template(PILLOWS) is None:
                return None
            catalog.place(batch, "sofa", position, rotation, (w, d, h), "plain")
            hw, hd = w / 2, d / 2
            pw = min(1.0, w * 0.42)
            add(PILLOWS, (pw, 0.5, 0.42), z0=0.46, local=(-hw + 0.2 + pw / 2, -hd + 0.42), stretch=False)
            return made
        if kind == "plant":
            pot, plant = self.template(POT), self.template(PLANT)
            if pot is None or plant is None:
                return None
            ps = min(w, d) * 0.8 / max(pot.size[0], pot.size[1])
            pot_h = pot.size[2] * ps
            add(POT, (pot.size[0] * ps, pot.size[1] * ps, pot_h), stretch=False)
            pl = min(w, d) * 1.25
            add(PLANT, (pl, pl, max(h - pot_h, 0.3)), z0=pot_h * 0.82, stretch=False)
            return made
        if kind == "tv_unit":
            if self.template(CABINET) is None:
                return None
            add(CABINET, (w, d, h))
            catalog.place_part(batch, "tv_screen", position, rotation, (w, d, h))
            add(VASE, (0.16, 0.16, 0.3), z0=h, local=(w / 2 - 0.22, 0.0), stretch=False)
            return made
        if kind == "dining_table":
            chair = self.template(MODELS["chair"])
            if chair is None:
                return None
            catalog.place(batch, "dining_table", position, rotation, (w, d, h), "nochairs")
            seats = int(variant) if variant and variant.isdigit() else (6 if w >= 1.6 else 4)
            hw, hd = w / 2, d / 2
            per_side = max(1, (seats - (2 if seats >= 6 else 0)) // 2)
            cs = (0.48, 0.55, 0.95)
            for i in range(per_side):
                x = -hw + (i + 0.5) * w / per_side
                for side in (-1, 1):  # chairs face the table
                    rot = rotation + (0.0 if side < 0 else 180.0)
                    px, py = _local_to_plan(position, rotation, x, side * (hd + 0.18))
                    ob = self.add(MODELS["chair"], (px, py), rot, cs, parent, extras)
                    if ob is not None:
                        made.append(ob)
            if seats >= 6:
                for side in (-1, 1):
                    rot = rotation + (-90.0 if side < 0 else 90.0)
                    px, py = _local_to_plan(position, rotation, side * (hw + 0.2), 0.0)
                    ob = self.add(MODELS["chair"], (px, py), rot, cs, parent, extras)
                    if ob is not None:
                        made.append(ob)
            lamp = self.template(PENDANT)
            if lamp is not None and ceiling > h + 1.2:
                drop = min(lamp.size[2], ceiling - h - 0.85)
                for x in (-w / 4, w / 4) if w >= 1.5 else (0.0,):
                    add(PENDANT, (0.32, 0.32, drop), z0=ceiling - drop, local=(x, 0.0), stretch=False)
            return made
        return None


def _local_to_plan(position: tuple[float, float], rotation: float, x: float, y: float) -> tuple[float, float]:
    """Item-frame offset (x right, y front) to plan coordinates, as catalog.Frame does."""
    t = math.radians(rotation)
    dx, dy = math.cos(t), math.sin(t)
    lx, ly = dy, -dx
    b = -y
    return position[0] + dx * x + lx * b, position[1] + dy * x + ly * b


def _coords(me: bpy.types.Mesh) -> np.ndarray:
    co = np.empty(len(me.vertices) * 3, np.float64)
    me.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def _fit_axis(x: np.ndarray, size: float, target: float, core: float) -> np.ndarray:
    """Stretch the middle ``core`` of an axis so the whole spans ``target``; ends keep their shape."""
    if size <= 1e-6 or abs(target - size) < 1e-4:
        return x
    half, thalf = size / 2, target / 2
    inner = core * half
    outer = half - inner
    if thalf <= outer * 1.05:  # too small to keep the ends: scale everything
        return x * (target / size)
    k = (thalf - outer) / inner
    shift = thalf - half
    return np.where(np.abs(x) <= inner, x * k, x + np.sign(x) * shift)


def _join(parts: list[bpy.types.Mesh], name: str) -> bpy.types.Mesh:
    if len(parts) == 1:
        parts[0].name = name
        return parts[0]
    obs = []
    for i, me in enumerate(parts):
        ob = bpy.data.objects.new(f"{name}.{i}", me)
        bpy.context.scene.collection.objects.link(ob)
        obs.append(ob)
    with bpy.context.temp_override(active_object=obs[0], selected_editable_objects=obs, selected_objects=obs):
        bpy.ops.object.join()
    mesh = obs[0].data
    mesh.name = name
    bpy.data.objects.remove(obs[0], do_unlink=True)
    return mesh


def _decimate(mesh: bpy.types.Mesh, max_tris: int) -> bpy.types.Mesh:
    tris = sum(len(p.vertices) - 2 for p in mesh.polygons)
    if tris <= max_tris:
        return mesh
    ob = bpy.data.objects.new("_decimate", mesh)
    bpy.context.scene.collection.objects.link(ob)
    mod = ob.modifiers.new("dec", "DECIMATE")
    mod.ratio = max_tris / tris
    mod.use_collapse_triangulate = True
    dg = bpy.context.evaluated_depsgraph_get()
    out = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    out.name = mesh.name
    bpy.data.objects.remove(ob, do_unlink=True)
    bpy.data.meshes.remove(mesh)
    return out
