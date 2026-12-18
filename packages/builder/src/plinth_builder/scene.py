"""The only module that talks to Blender (``bpy``): materials, objects, export."""

from __future__ import annotations

import contextlib
import json
import math
from pathlib import Path
from typing import Any

import bpy
import numpy as np

from . import assets
from .mesh import MeshBatch
from .textures import Texture


def reset() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.objects):
        for block in list(coll):
            coll.remove(block)


def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_linear(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(_srgb_to_linear(int(h[i : i + 2], 16) / 255) for i in (0, 2, 4))  # type: ignore[return-value]


def _to_linear(x: np.ndarray) -> np.ndarray:
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def _to_srgb(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def _load_pixels(path: Path, size: int) -> np.ndarray:
    """Read a JPEG as (h, w, 4) floats as stored (no colour conversion), resized to ``size``."""
    img = bpy.data.images.load(str(path), check_existing=False)
    try:
        img.colorspace_settings.name = "Non-Color"
        if img.size[0] != size or img.size[1] != size:
            img.scale(size, size)
        w, h = img.size
        px = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(px)
        return px.reshape(h, w, 4)
    finally:
        bpy.data.images.remove(img)


class Materials:
    """Creates Blender materials lazily from a palette and remembers texture scales."""

    def __init__(
        self, palette: dict[str, Any], textures: dict[str, Texture], photo_size: int = 512, photo: bool = True
    ):
        self.palette = palette["materials"]
        self.textures = textures
        self.photo_size = photo_size
        self.photo = photo
        self._mats: dict[str, bpy.types.Material] = {}
        self._images: dict[str, bpy.types.Image] = {}
        self.uv_scale: dict[str, float] = {}
        self.photo_sets: set[str] = set()

    def get(self, key: str) -> bpy.types.Material:
        if key in self._mats:
            return self._mats[key]
        spec = self.palette.get(key) or {"color": "#ff00ff", "rough": 0.5}
        m = bpy.data.materials.new(key)
        if m.node_tree is None:  # Blender < 5 creates materials without nodes
            m.use_nodes = True
        nt = m.node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (*hex_to_linear(spec.get("color", "#cccccc")), 1.0)
        bsdf.inputs["Roughness"].default_value = float(spec.get("rough", 0.6))
        bsdf.inputs["Metallic"].default_value = float(spec.get("metal", 0.0))
        m.diffuse_color = (*hex_to_linear(spec.get("color", "#cccccc")), 1.0)
        emit = spec.get("emit")
        if emit:
            bsdf.inputs["Emission Color"].default_value = (*hex_to_linear(spec.get("color", "#ffffff")), 1.0)
            bsdf.inputs["Emission Strength"].default_value = float(emit)
        alpha = spec.get("alpha")
        if alpha is not None:
            bsdf.inputs["Alpha"].default_value = float(alpha)
            for attr, val in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
                if hasattr(m, attr):
                    with contextlib.suppress(TypeError, ValueError):
                        setattr(m, attr, val)
        photo = spec.get("photo")
        files = assets.texture(photo["set"]) if photo and self.photo else None
        tex_key = spec.get("texture")
        if photo and files:
            self._photo(nt, bsdf, spec, photo, files)
            self.uv_scale[key] = float(photo["size"])
            self.photo_sets.add(photo["set"])
        elif tex_key and tex_key in self.textures:
            tex = self.textures[tex_key]
            node = nt.nodes.new("ShaderNodeTexImage")
            node.image = self._image(tex)
            node.interpolation = "Linear"
            nt.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
            self.uv_scale[key] = tex.world_size
        self._mats[key] = m
        return m

    def _photo(self, nt: Any, bsdf: Any, spec: dict[str, Any], photo: dict[str, Any], files: dict[str, Path]) -> None:
        """Wire a photographed PBR set: colour, roughness (glTF ORM layout) and normal map."""
        name = photo["set"]
        tint = spec.get("tint") or spec.get("color", "#cccccc")
        rough = float(spec.get("rough", 0.6))
        n = self.photo_size
        diff = self._cached(f"{name}_c_{tint.lstrip('#')}", lambda: self._tinted(files["diff"], tint, n), False)
        orm = self._cached(f"{name}_orm_{round(rough * 100)}", lambda: self._orm(files["arm"], rough, n), True)
        nor = self._cached(f"{name}_n", lambda: _load_pixels(files["nor_gl"], n), True)
        uv = nt.nodes.new("ShaderNodeUVMap")
        uv.uv_map = "UVMap"
        vec = uv.outputs["UV"]
        if photo.get("rotate"):
            mp = nt.nodes.new("ShaderNodeMapping")
            mp.vector_type = "POINT"
            mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(float(photo["rotate"])))
            nt.links.new(vec, mp.inputs["Vector"])
            vec = mp.outputs["Vector"]
        nodes = []
        for img in (diff, orm, nor):
            node = nt.nodes.new("ShaderNodeTexImage")
            node.image = img
            node.interpolation = "Linear"
            nt.links.new(vec, node.inputs["Vector"])
            nodes.append(node)
        nt.links.new(nodes[0].outputs["Color"], bsdf.inputs["Base Color"])
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(nodes[1].outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.uv_map = "UVMap"
        nt.links.new(nodes[2].outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

    def _cached(self, name: str, make: Any, linear: bool) -> bpy.types.Image:
        if name in self._images:
            return self._images[name]
        px = make()
        h, w, _ = px.shape
        img = bpy.data.images.new(name, width=w, height=h, alpha=False)
        if linear:
            img.colorspace_settings.name = "Non-Color"
        img.pixels.foreach_set(px.ravel())
        img.file_format = "PNG"
        img.pack()
        self._images[name] = img
        return img

    @staticmethod
    def _tinted(path: Path, tint: str, size: int) -> np.ndarray:
        """Shift a photo's colour so its average (in linear light) is ``tint``; keeps its detail."""
        px = _load_pixels(path, size)
        lin = _to_linear(px[..., :3].astype(np.float64))
        mean = lin.reshape(-1, 3).mean(axis=0)
        target = np.array(hex_to_linear(tint))
        lin = lin * (target / np.maximum(mean, 1e-4))
        px[..., :3] = _to_srgb(lin)
        px[..., 3] = 1.0
        return px

    @staticmethod
    def _orm(path: Path, rough: float, size: int) -> np.ndarray:
        """Occlusion in R, roughness scaled to average ``rough`` in G, metal 0 in B."""
        px = _load_pixels(path, size)
        g = px[..., 1].astype(np.float64)
        px[..., 1] = np.clip(g * (rough / max(float(g.mean()), 1e-3)), 0.03, 1.0)
        px[..., 2] = 0.0
        px[..., 3] = 1.0
        return px

    def _image(self, tex: Texture) -> bpy.types.Image:
        if tex.name in self._images:
            return self._images[tex.name]
        h, w, _ = tex.pixels.shape
        img = bpy.data.images.new(tex.name, width=w, height=h, alpha=False)
        rgba = np.ones((h, w, 4), np.float32)
        rgba[..., :3] = tex.pixels[::-1]  # Blender stores rows bottom-up
        img.pixels.foreach_set(rgba.ravel())
        img.file_format = "JPEG"
        img.pack()
        self._images[tex.name] = img
        return img


def new_empty(
    name: str, parent: bpy.types.Object | None = None, z: float = 0.0, extras: dict[str, Any] | None = None
) -> bpy.types.Object:
    ob = bpy.data.objects.new(name, None)
    ob.empty_display_type = "PLAIN_AXES"
    bpy.context.scene.collection.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    ob.location = (0.0, 0.0, z)
    for k, v in (extras or {}).items():
        ob[k] = v
    return ob


def batch_to_object(
    batch: MeshBatch,
    mats: Materials,
    parent: bpy.types.Object | None,
    extras: dict[str, Any] | None = None,
    rounding: dict[str, float] | None = None,
) -> bpy.types.Object | None:
    """Turn a MeshBatch into one Blender object with merged vertices and planar UVs."""
    if not batch.faces:
        return None
    me = bpy.data.meshes.new(batch.name)
    me.from_pydata(batch.verts, [], batch.faces)
    keys: list[str] = []
    for k in batch.face_mats:
        if k not in keys:
            keys.append(k)
    for k in keys:
        me.materials.append(mats.get(k))
    idx = {k: i for i, k in enumerate(keys)}
    me.polygons.foreach_set("material_index", [idx[k] for k in batch.face_mats])
    me.polygons.foreach_set("use_smooth", batch.smooth)
    _planar_uvs(me, keys, mats.uv_scale)
    me.validate(clean_customdata=False)
    me.update()
    ob = bpy.data.objects.new(batch.name, me)
    bpy.context.scene.collection.objects.link(ob)
    if rounding:
        _round_edges(ob, batch, rounding)
        # The bevel modifier interpolates UVs on several threads, which can move the last bit
        # of a coordinate from run to run; projecting again from the rounded shape keeps the
        # output identical for the same plan.
        ob.data.uv_layers.remove(ob.data.uv_layers["UVMap"])
        _planar_uvs(ob.data, keys, mats.uv_scale)
    if parent is not None:
        ob.parent = parent
    for k, v in (extras or {}).items():
        ob[k] = v
    return ob


# Edge radius by material for furniture: upholstery is soft and round, joinery crisp.
SOFT_EDGES = 0.035
EDGE_RADIUS: dict[str, float] = {
    "fabric_main": SOFT_EDGES,
    "fabric_accent": SOFT_EDGES,
    "fabric_warm": SOFT_EDGES,
    "bedding": SOFT_EDGES,
    "duvet": 0.02,
    "rug": 0.0,
    "screen": 0.0,
    "mirror": 0.0,
    "leaf": 0.0,
    "*": 0.006,
}


def _round_edges(ob: bpy.types.Object, batch: MeshBatch, radius: dict[str, float]) -> None:
    """Weld each box or cylinder into a closed solid, then bevel its edges by material.

    Real furniture has no knife-sharp edges; a few millimetres of rounding on
    joinery and a few centimetres on cushions is most of what makes simple
    shapes read as made objects. Bevel weights carry the per-material radius.
    """
    import bmesh

    me = ob.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    by_island: dict[int, set[Any]] = {}
    for f, isl in zip(bm.faces, batch.islands, strict=True):
        if isl >= 0:
            by_island.setdefault(isl, set()).update(f.verts)
    bm.verts.index_update()
    for verts in by_island.values():
        # sorted: a set's order follows memory addresses, and the merge keeps whichever vertex
        # comes first, so an unsorted list gave a slightly different mesh on every run
        bmesh.ops.remove_doubles(bm, verts=sorted(verts, key=lambda v: v.index), dist=1e-5)
    keys = [m.name for m in me.materials]
    soft_r = max(radius.values()) or 1.0
    hard_r = radius.get("*", 0.0) or 1.0
    soft = bm.edges.layers.float.new("plinth_soft")
    hard = bm.edges.layers.float.new("plinth_hard")
    for e in bm.edges:
        if len(e.link_faces) != 2 or e.calc_face_angle(0.0) < math.radians(35):
            continue
        r = min(radius.get(keys[f.material_index], radius.get("*", 0.0)) for f in e.link_faces)
        # keep the bevel within a third of the shortest neighbouring edge, so thin parts survive
        r = min(r, min(o.calc_length() for f in e.link_faces for o in f.edges) / 3)
        if r > hard_r * 1.5:
            e[soft] = r / soft_r
        elif r > 0:
            e[hard] = r / hard_r
    for f in bm.faces:
        f.smooth = True
    bm.to_mesh(me)
    bm.free()
    for name, width, segments in (("plinth_soft", soft_r, 3), ("plinth_hard", hard_r, 1)):
        mod = ob.modifiers.new(name, "BEVEL")
        mod.width = width
        mod.segments = segments
        mod.limit_method = "WEIGHT"
        mod.edge_weight = name
        mod.harden_normals = True
        mod.miter_outer = "MITER_ARC"
    dg = bpy.context.evaluated_depsgraph_get()
    new = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    ob.modifiers.clear()
    old = ob.data
    ob.data = new
    new.name = old.name
    for name in ("plinth_soft", "plinth_hard"):
        if name in new.attributes:
            new.attributes.remove(new.attributes[name])
    bpy.data.meshes.remove(old)


def _planar_uvs(me: bpy.types.Mesh, keys: list[str], scales: dict[str, float]) -> None:
    """Box-project UVs in metres so textures keep real-world size."""
    uv = me.uv_layers.new(name="UVMap")
    co = [v.co for v in me.vertices]
    data = uv.data
    for poly in me.polygons:
        s = scales.get(keys[poly.material_index], 1.0)
        nx, ny, nz = (abs(c) for c in poly.normal)
        for li in poly.loop_indices:
            p = co[me.loops[li].vertex_index]
            if nz >= nx and nz >= ny:
                u, v = p.x, p.y
            elif nx >= ny:
                u, v = p.y, p.z
            else:
                u, v = p.x, p.z
            data[li].uv = (u / s, v / s)


def draco_available() -> bool:
    """The PyPI ``bpy`` wheel ships without the Draco bridge library; full Blender has it."""
    try:
        from io_scene_gltf2.io.com import library  # type: ignore[import-not-found,unused-ignore]

        p = library.dll_path("bf_intern_draco_bridge", "Draco")
        return p is not None and p.is_file()
    except Exception:
        return False


def export_glb(path: Path, draco: bool = False) -> None:
    kwargs: dict[str, Any] = dict(
        filepath=str(path),
        export_format="GLB",
        export_yup=True,
        export_apply=True,
        export_extras=True,
        export_cameras=False,
        export_lights=False,
        export_materials="EXPORT",
        export_image_format="WEBP",
        export_normals=True,
        export_texcoords=True,
        export_tangents=False,
        export_vertex_color="NONE",
    )
    if draco:
        kwargs.update(export_draco_mesh_compression_enable=True, export_draco_mesh_compression_level=6)
    try:
        bpy.ops.export_scene.gltf(**kwargs, export_image_quality=82)
    except TypeError:
        bpy.ops.export_scene.gltf(**kwargs)


def count_triangles() -> int:
    tris = 0
    for ob in bpy.data.objects:
        if ob.type == "MESH":
            for p in ob.data.polygons:
                tris += max(1, len(p.vertices) - 2)
    return tris


def dump_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, default=_json_default), encoding="utf-8")


def _json_default(o: Any) -> Any:
    if isinstance(o, float) and math.isnan(o):
        return None
    raise TypeError(type(o))
