"""The sky outside the windows: one photographed CC0 HDRI, the same for every plan.

It is used twice, from the same pixels, so what you see outside matches the
light that came in:

* in the bake, as the world light (the sun's hot spot clamped away, because the
  sun lamp already gives the sharp sunlight), turned so its sun sits where the
  sun lamp is;
* in the viewer, as the background through the windows: an 8-bit, gently tone
  mapped panorama, carried inside the glb on a tiny hidden mesh
  (``plinth_kind=sky``) so every way the model is served (the API, shared
  links, the static demo) gets it without extra files. Its extras say how far
  to turn it (``plinth_sky_rotation``, degrees about the up axis, in three.js
  ``scene.backgroundRotation`` terms).

When the HDRI is not downloaded (``scripts/fetch_assets.py``), the bake keeps
its plain gradient sky and no sky mesh is written.
"""

from __future__ import annotations

import math
from functools import cache
from typing import Any

import bpy
import numpy as np

from . import assets

NAME = "green_point_park"
SUN_CLAMP = 12.0  # linear radiance above this is the sun's disc; the sun lamp stands in for it
SKY_MEAN = 0.55  # mean radiance of the upper half after clamping, to match the old gradient sky
VIEW_SIZE = (2048, 1024)


@cache
def _pixels(name: str) -> tuple[np.ndarray, float] | None:
    """The HDRI as linear RGB, top row first, plus the u (0..1) of its sun."""
    files = assets.sky(name)
    if files is None:
        return None
    img = bpy.data.images.load(str(files["hdr"]))
    try:
        w, h = img.size
        px = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(px)
    finally:
        bpy.data.images.remove(img)
    rgb = px.reshape(h, w, 4)[::-1, :, :3].copy()
    sun = assets.lock()["skies"][name].get("sun", {})
    u = float(sun.get("u", float(np.unravel_index(rgb.mean(axis=2).argmax(), (h, w))[1]) / w))
    return rgb, u


def available(name: str = NAME) -> bool:
    return assets.sky(name) is not None


def blender_rotation(u: float, azimuth: float) -> float:
    """Mapping-node turn (radians about z) that puts the HDRI's sun at ``azimuth``.

    Blender's equirectangular lookup puts direction angle ``phi`` (anticlockwise
    from +x) at ``u = (180 - phi) / 360 + 0.5``. The plan's azimuth is clockwise
    from up the page (+y in Blender), so the sun sits at ``phi = 90 - azimuth``.
    A Mapping node turns the lookup vector, which turns the picture the other way.
    """
    phi_hdri = 180.0 - (u - 0.5) * 360.0
    return math.radians(phi_hdri - (90.0 - azimuth))


def three_rotation(u: float, azimuth: float) -> float:
    """``scene.backgroundRotation.y`` (degrees) that puts the HDRI's sun at ``azimuth``.

    three.js looks up equirectangular maps at ``u = atan2(z, x) / 2pi + 0.5`` in
    its y-up frame, where Blender's (x, y) becomes (x, -z), so the sun's angle
    there is ``azimuth - 90``. The background rotation turns the picture itself,
    and a positive turn about y lowers ``atan2(z, x)``.
    """
    return ((u - 0.5) * 360.0 - (azimuth - 90.0) + 180.0) % 360.0 - 180.0


def world(azimuth: float, name: str = NAME) -> bool:
    """Make the HDRI the world light for a bake. Returns False when it is missing."""
    got = _pixels(name)
    if got is None:
        return False
    rgb, u = got
    h, w, _ = rgb.shape
    lum = rgb.mean(axis=2, keepdims=True)
    clamped = rgb * np.minimum(1.0, SUN_CLAMP / np.maximum(lum, 1e-6))
    upper = clamped[: h // 2].mean()
    clamped *= SKY_MEAN / max(float(upper), 1e-6)
    img = bpy.data.images.new("plinth_sky_hdr", w, h, alpha=False, float_buffer=True)
    # before the pixels: changing the colour space of a new image regenerates it, as black
    img.colorspace_settings.name = "Linear Rec.709" if _has_space("Linear Rec.709") else "Non-Color"
    buf = np.ones((h, w, 4), np.float32)
    buf[..., :3] = clamped[::-1]
    img.pixels.foreach_set(buf.ravel())

    wd = bpy.data.worlds.new("plinth_sky")
    bpy.context.scene.world = wd
    if wd.node_tree is None:
        wd.use_nodes = True
    nt = wd.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = img
    env.interpolation = "Linear"
    coord = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Rotation"].default_value = (0.0, 0.0, blender_rotation(u, azimuth))
    nt.links.new(coord.outputs["Generated"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])
    nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 1.0
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    return True


def _has_space(name: str) -> bool:
    try:
        items = bpy.types.ColorManagedInputColorspaceSettings.bl_rna.properties["name"].enum_items
        return name in items
    except (KeyError, AttributeError):
        return False


def view_pixels(name: str = NAME, size: tuple[int, int] = VIEW_SIZE) -> np.ndarray | None:
    """The panorama for the viewer: display-ready sRGB values in 0..1, top row first."""
    got = _pixels(name)
    if got is None:
        return None
    rgb, _ = got
    h, w, _ = rgb.shape
    if (w, h) != size:
        ys = (np.arange(size[1]) + 0.5) * h / size[1] - 0.5
        xs = (np.arange(size[0]) + 0.5) * w / size[0] - 0.5
        rgb = _bilinear(rgb, ys, xs)
    lum = rgb.mean(axis=2)
    # Expose for the sky near the horizon, as a camera inside would see through a window.
    band = lum[int(size[1] * 0.35) : int(size[1] * 0.5)]
    x = rgb * (0.55 / max(float(np.median(band)), 1e-6))
    x = x / (1.0 + x / 4.0)  # soft shoulder so clouds keep detail
    x = np.clip(x / (1.0 / (1.0 + 1.0 / 4.0) * 1.15), 0.0, 1.0)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def _bilinear(img: np.ndarray, ys: np.ndarray, xs: np.ndarray) -> np.ndarray:
    h, w, _ = img.shape
    y0 = np.clip(np.floor(ys).astype(int), 0, h - 1)
    x0 = np.floor(xs).astype(int) % w
    y1 = np.clip(y0 + 1, 0, h - 1)
    x1 = (x0 + 1) % w
    fy = np.clip(ys - np.floor(ys), 0, 1)[:, None, None]
    fx = (xs - np.floor(xs))[None, :, None]
    a = img[y0][:, x0] * (1 - fx) + img[y0][:, x1] * fx
    b = img[y1][:, x0] * (1 - fx) + img[y1][:, x1] * fx
    out: np.ndarray = a * (1 - fy) + b * fy
    return out


def view_object(azimuth: float, parent: Any, name: str = NAME) -> Any | None:
    """A tiny hidden mesh whose texture is the background panorama (see the module notes)."""
    px = view_pixels(name)
    if px is None:
        return None
    _, u = _pixels(name)  # type: ignore[misc]
    h, w, _ = px.shape
    img = bpy.data.images.new("plinth_sky", w, h, alpha=False)
    # Values are already display sRGB; keep them as they are. This must come before the
    # pixels: changing the colour space of a new image regenerates it, as black.
    img.colorspace_settings.name = "Non-Color"
    buf = np.ones((h, w, 4), np.float32)
    # Blender stores the bottom row first, so this writes the file with the sky at the bottom.
    # glTF textures are uploaded unflipped, which is what three.js expects for an equirect map.
    buf[..., :3] = px
    img.pixels.foreach_set(buf.ravel())
    img.pack()

    mat = bpy.data.materials.new("sky")
    if mat.node_tree is None:
        mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 1.0

    me = bpy.data.meshes.new("sky")
    me.from_pydata([(0.0, 0.0, -50.0), (0.01, 0.0, -50.0), (0.0, 0.01, -50.0)], [], [(0, 1, 2)])
    me.uv_layers.new(name="UVMap")
    me.materials.append(mat)
    ob = bpy.data.objects.new("sky", me)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    ob["plinth_kind"] = "sky"
    ob["plinth_sky_rotation"] = round(three_rotation(u, azimuth), 3)
    ob["plinth_sky_credit"] = f"{name} (Poly Haven, CC0)"
    return ob
