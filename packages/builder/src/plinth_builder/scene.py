"""The only module that talks to Blender (``bpy``): materials, objects, export."""

from __future__ import annotations

import contextlib
import json
import math
from pathlib import Path
from typing import Any

import bpy
import numpy as np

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


class Materials:
    """Creates Blender materials lazily from a palette and remembers texture scales."""

    def __init__(self, palette: dict[str, Any], textures: dict[str, Texture]):
        self.palette = palette["materials"]
        self.textures = textures
        self._mats: dict[str, bpy.types.Material] = {}
        self._images: dict[str, bpy.types.Image] = {}
        self.uv_scale: dict[str, float] = {}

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
        alpha = spec.get("alpha")
        if alpha is not None:
            bsdf.inputs["Alpha"].default_value = float(alpha)
            for attr, val in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
                if hasattr(m, attr):
                    with contextlib.suppress(TypeError, ValueError):
                        setattr(m, attr, val)
        tex_key = spec.get("texture")
        if tex_key and tex_key in self.textures:
            tex = self.textures[tex_key]
            node = nt.nodes.new("ShaderNodeTexImage")
            node.image = self._image(tex)
            node.interpolation = "Linear"
            nt.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
            self.uv_scale[key] = tex.world_size
        self._mats[key] = m
        return m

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
    if parent is not None:
        ob.parent = parent
    for k, v in (extras or {}).items():
        ob[k] = v
    return ob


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
        export_image_format="JPEG",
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
