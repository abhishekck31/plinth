"""Baked lighting: Cycles on the CPU bakes light into one lightmap per level.

The bake runs once per build. Every opaque object gets a second UV map
(``Lightmap``), packed together with the other objects of its level, and
Cycles bakes the diffuse light that reaches each texel (direct and indirect,
without the surface colour). The viewer multiplies that light by the
material's own colour and textures, so walls keep sharp tiles and paint while
the light is soft, bounced and shadowed like a render.

Light setup, always the same so builds are reproducible:

* a sun at a fixed angle with a soft disc, through every window;
* a photographed sky (``sky.py``) turned to match the sun, or a pale gradient
  dome when that file is not downloaded;
* one warm, soft ceiling light per indoor room, like a photographer's fill;
* a small warm spot under each recessed downlight, which draws the soft
  scallops of light real ceiling fixtures leave on walls.

Results are stored 8-bit: the texel is ``light / scale`` with the sRGB curve
(more precision in the shadows), and ``scale`` goes into the glTF extras, so the
viewer can undo it exactly: decode as sRGB, multiply by ``scale``.
"""

from __future__ import annotations

import ctypes
import math
import os
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import bpy
import numpy as np

from . import sky

SKIP_KINDS = {"glass", "sky"}
# Furniture texels per metre, relative to the rooms: its light changes slowly over small parts.
FURNITURE_DENSITY = 0.6


@dataclass(frozen=True)
class BakeQuality:
    name: str
    px_per_m: float  # lightmap texels per metre of surface
    samples: int
    max_size: int
    min_size: int = 256


QUALITIES: dict[str, BakeQuality] = {
    "draft": BakeQuality("draft", 6, 8, 512, 128),
    "standard": BakeQuality("standard", 12, 24, 2048),
    "high": BakeQuality("high", 28, 128, 4096),
}


@dataclass
class RoomLight:
    """An area light under the ceiling of one indoor room, in model metres (Blender z up)."""

    center: tuple[float, float, float]
    size: tuple[float, float]
    area_m2: float


@dataclass
class Lightmap:
    group: str
    objects: list[str]
    jpeg: bytes
    scale: float
    size: int


@dataclass
class BakeResult:
    lightmaps: list[Lightmap] = field(default_factory=list)
    seconds: float = 0.0
    quality: str = "standard"
    sun: dict[str, float] = field(default_factory=dict)
    exposure: float = 1.0  # suggested viewer exposure for AgX, calibrated so typical indoor walls read as light


# ---------------------------------------------------------------- light rig


def _world(strength: float) -> None:
    w = bpy.data.worlds.new("plinth_sky")
    bpy.context.scene.world = w
    if w.node_tree is None:
        w.use_nodes = True
    nt = w.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    # Sky above, warm ground bounce below: a gradient on the ray's z.
    coord = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.45
    ramp.color_ramp.elements[0].color = (0.36, 0.33, 0.29, 1.0)
    ramp.color_ramp.elements[1].position = 0.75
    ramp.color_ramp.elements[1].color = (0.55, 0.70, 0.95, 1.0)
    maprange = nt.nodes.new("ShaderNodeMapRange")
    maprange.inputs["From Min"].default_value = -1.0
    maprange.inputs["From Max"].default_value = 1.0
    nt.links.new(coord.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], maprange.inputs["Value"])
    nt.links.new(maprange.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = strength
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def _sun(azimuth_deg: float, elevation_deg: float, strength: float) -> bpy.types.Object:
    ld = bpy.data.lights.new("plinth_sun", "SUN")
    ld.energy = strength
    ld.angle = math.radians(1.5)
    ld.color = (1.0, 0.95, 0.88)
    ob = bpy.data.objects.new("plinth_sun", ld)
    bpy.context.scene.collection.objects.link(ob)
    # A Blender sun shines down its local -z. Tilted by (90 - elevation) about x it shines towards
    # +y (up the page), i.e. it sits in the south (azimuth 180). Turning about z is anticlockwise
    # on the page, so azimuth (clockwise from up the page) a needs a turn of 180 - a.
    ob.rotation_euler = (math.radians(90 - elevation_deg), 0.0, math.radians(180 - azimuth_deg))
    return ob


def _fixture(i: int, pos: tuple[float, float, float], watts: float) -> bpy.types.Object:
    """A recessed downlight: a warm spot pointing straight down with a soft edge."""
    ld = bpy.data.lights.new(f"plinth_fixture_{i}", "SPOT")
    ld.energy = watts
    ld.spot_size = math.radians(110)
    ld.spot_blend = 0.7
    ld.shadow_soft_size = 0.04
    ld.color = (1.0, 0.83, 0.64)
    ob = bpy.data.objects.new(f"plinth_fixture_{i}", ld)
    ob.location = pos
    bpy.context.scene.collection.objects.link(ob)
    return ob


def _room_light(i: int, rl: RoomLight, watts_per_m2: float) -> bpy.types.Object:
    ld = bpy.data.lights.new(f"plinth_room_{i}", "AREA")
    ld.shape = "RECTANGLE"
    ld.size, ld.size_y = max(0.4, rl.size[0]), max(0.4, rl.size[1])
    ld.energy = watts_per_m2 * rl.area_m2
    ld.color = (1.0, 0.86, 0.72)
    if hasattr(ld, "use_shadow"):
        ld.use_shadow = True
    ob = bpy.data.objects.new(f"plinth_room_{i}", ld)
    ob.location = rl.center
    bpy.context.scene.collection.objects.link(ob)
    return ob


# ---------------------------------------------------------------- UVs


def _select_only(objs: Iterable[bpy.types.Object]) -> None:
    vl = bpy.context.view_layer
    for o in bpy.context.scene.objects:
        o.select_set(False)
    objs = list(objs)
    for o in objs:
        o.select_set(True)
    vl.objects.active = objs[0]


def _lightmap_uvs(objs: list[bpy.types.Object], margin: float) -> None:
    """Pack every object of a group into one shared 0..1 UV square (``Lightmap``).

    Blender unwraps objects one by one, so the group is copied into a single
    temporary mesh (world space) and unwrapped once. Touching pieces are welded
    first, so a wall built from several runs becomes one UV island with no
    seams where the runs meet. The UVs are then copied back loop by loop.
    """
    import bmesh

    bm = bmesh.new()
    src_layer = bm.faces.layers.int.new("src")
    base = 0
    for o in objs:
        me = o.data
        mw = o.matrix_world
        verts = [bm.verts.new(mw @ v.co) for v in me.vertices]
        for p in me.polygons:
            try:
                f = bm.faces.new([verts[i] for i in p.vertices])
            except ValueError:  # duplicate face: leave it out of the unwrap
                continue
            f[src_layer] = base + p.index
        base += len(me.polygons)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    tmp = bpy.data.meshes.new("plinth_lm_tmp")
    bm.to_mesh(tmp)
    bm.free()
    tob = bpy.data.objects.new("plinth_lm_tmp", tmp)
    bpy.context.scene.collection.objects.link(tob)
    tmp.uv_layers.new(name="Lightmap")
    _select_only([tob])
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(
        angle_limit=math.radians(66),
        island_margin=margin,
        area_weight=0.0,
        correct_aspect=True,
        scale_to_bounds=False,
    )
    bpy.ops.object.mode_set(mode="OBJECT")
    flat = np.empty(len(tmp.loops) * 2, np.float32)
    tmp.uv_layers["Lightmap"].data.foreach_get("uv", flat)
    uv = flat.reshape(-1, 2)
    n = len(tmp.polygons)
    tstart = np.empty(n, int)
    ttotal = np.empty(n, int)
    tsrc = np.empty(n, int)
    tmp.polygons.foreach_get("loop_start", tstart)
    tmp.polygons.foreach_get("loop_total", ttotal)
    tmp.attributes["src"].data.foreach_get("value", tsrc)
    by_src = {int(s): (int(a), int(t)) for s, a, t in zip(tsrc, tstart, ttotal, strict=True)}
    base = 0
    for o in objs:
        me = o.data
        out = np.zeros((len(me.loops), 2), np.float32)
        for p in me.polygons:
            hit = by_src.get(base + p.index)
            if hit is None or hit[1] != p.loop_total:
                continue
            out[p.loop_start : p.loop_start + p.loop_total] = uv[hit[0] : hit[0] + hit[1]]
        base += len(me.polygons)
        lm = me.uv_layers.get("Lightmap") or me.uv_layers.new(name="Lightmap")
        lm.data.foreach_set("uv", out.ravel())
        me.uv_layers[0].active_render = True
        me.uv_layers.active = me.uv_layers[0]
    bpy.data.objects.remove(tob, do_unlink=True)
    bpy.data.meshes.remove(tmp)


def _surface_area(objs: list[bpy.types.Object]) -> float:
    return sum(p.area for o in objs for p in o.data.polygons)


def _atlas_size(area: float, q: BakeQuality) -> int:
    px = math.sqrt(max(area, 1.0) / 0.55) * q.px_per_m  # smart_project fills about half the square
    return int(min(q.max_size, max(q.min_size, math.ceil(px / 64) * 64)))


# ---------------------------------------------------------------- bake


class _BakeTargets:
    """Adds an image node to every material and flips it to the active node for baking.

    Metals don't take diffuse light in Cycles, so they bake as dielectrics of
    the same colour; the change is undone after the bake.
    """

    def __init__(self) -> None:
        self.saved: list[tuple[Any, float]] = []
        for m in bpy.data.materials:
            nt = m.node_tree
            if nt is None:
                continue
            for n in nt.nodes:
                if n.type == "BSDF_PRINCIPLED":
                    met = n.inputs["Metallic"]
                    if not met.is_linked and met.default_value > 0:
                        self.saved.append((met, met.default_value))
                        met.default_value = 0.0
            if "plinth_bake" not in nt.nodes:
                img = nt.nodes.new("ShaderNodeTexImage")
                img.name = "plinth_bake"

    def point(self, mat: bpy.types.Material, image: bpy.types.Image) -> None:
        nt = mat.node_tree
        if nt is not None and "plinth_bake" in nt.nodes:
            n = nt.nodes["plinth_bake"]
            n.image = image
            nt.nodes.active = n

    def restore(self) -> None:
        for sock, v in self.saved:
            sock.default_value = v
        for m in bpy.data.materials:
            nt = m.node_tree
            if nt is not None and "plinth_bake" in nt.nodes:
                nt.nodes.remove(nt.nodes["plinth_bake"])


def _joined_copy(objs: list[bpy.types.Object]) -> bpy.types.Object:
    """One new object holding a copy of every mesh in ``objs``, in world space."""
    coll = bpy.context.scene.collection
    dups = []
    for o in objs:
        d = o.copy()
        d.data = o.data.copy()
        d.modifiers.clear()
        d.hide_render = False
        coll.objects.link(d)
        dups.append(d)
    _select_only(dups)
    if len(dups) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    ob.data.uv_layers.active = ob.data.uv_layers["Lightmap"]
    return ob


def _pixels(img: bpy.types.Image) -> np.ndarray:
    w, h = img.size
    p = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(p)
    return p.reshape(h, w, 4)


def bake(
    groups: dict[str, list[bpy.types.Object]],
    room_lights: list[RoomLight],
    quality: str = "standard",
    sun: tuple[float, float] = (235.0, 40.0),
    progress: Callable[[str, float], None] | None = None,
    threads: int = 0,
    fixtures: list[tuple[float, float, float]] | None = None,
) -> BakeResult:
    """Bake a lightmap for every group. Returns JPEG bytes and scales; leaves the scene as it was."""
    q = QUALITIES[quality]
    say = progress or (lambda _m, _f: None)
    t0 = time.perf_counter()
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = q.samples
    sc.cycles.use_denoising = False
    sc.cycles.seed = 7
    sc.cycles.max_bounces = 4
    sc.cycles.diffuse_bounces = 3
    sc.cycles.glossy_bounces = 1
    sc.cycles.transmission_bounces = 2
    sc.cycles.transparent_max_bounces = 2
    sc.cycles.caustics_reflective = False
    sc.cycles.caustics_refractive = False
    sc.cycles.sample_clamp_indirect = 8.0
    if threads:
        sc.render.threads_mode = "FIXED"
        sc.render.threads = threads
    bk = sc.render.bake
    bk.target = "IMAGE_TEXTURES"
    bk.use_clear = True
    bk.margin_type = "EXTEND"

    if not sky.world(sun[0]):
        _world(0.9)
    lights = [_sun(sun[0], sun[1], 5.0)]
    fixtures = fixtures or []
    # With downlights, the room fill is lower and the spots carry the rest.
    lights += [_room_light(i, rl, 2.4 if fixtures else 3.5) for i, rl in enumerate(room_lights)]
    lights += [_fixture(i, p, 9.0) for i, p in enumerate(fixtures)]

    hidden = [o for o in sc.objects if o.type == "MESH" and o.get("plinth_kind") in SKIP_KINDS]
    for o in hidden:
        o.hide_render = True
    targets = _BakeTargets()
    result = BakeResult(quality=quality, sun={"azimuth": sun[0], "elevation": sun[1]})
    medians: list[float] = []
    jobs: list[tuple[str, list[bpy.types.Object], bpy.types.Image, int, bool]] = []
    swapped: list[tuple[bpy.types.Mesh, int, bpy.types.Material]] = []
    copies: list[bpy.types.Material] = []
    proxies: list[bpy.types.Object] = []
    try:
        names = list(groups)
        for gi, gname in enumerate(names):
            objs = [o for o in groups[gname] if o.type == "MESH" and len(o.data.polygons)]
            if not objs:
                continue
            furniture = all(o.get("plinth_kind") == "furniture" for o in objs)
            size = _atlas_size(_surface_area(objs) * (FURNITURE_DENSITY**2 if furniture else 1.0), q)
            say(f"unwrap {gname} ({size}px)", 0.2 * gi / len(names))
            _lightmap_uvs(objs, margin=2.0 / size)
            img = bpy.data.images.new(f"lm_{gname}", size, size, alpha=True, float_buffer=True)
            img.colorspace_settings.name = "Non-Color"
            # Each group bakes into its own image. Cycles writes an object's light into the
            # active image node of its materials, so every group gets its own copies of the
            # materials it uses, and all groups bake together in one pass (one scene sync).
            mine: dict[str, bpy.types.Material] = {}
            for o in objs:
                for i, mat in enumerate(o.data.materials):
                    if mat is None or mat in copies:  # a mesh shared by two objects is swapped once
                        continue
                    if mat.name not in mine:
                        c = mat.copy()
                        targets.point(c, img)
                        mine[mat.name] = c
                        copies.append(c)
                    swapped.append((o.data, i, mat))
                    o.data.materials[i] = mine[mat.name]
                o.data.uv_layers.active = o.data.uv_layers["Lightmap"]  # Cycles bakes into the active UV map
            jobs.append((gname, objs, img, size, furniture))
        if jobs:
            say(f"baking {len(jobs)} lightmaps", 0.2)
            bk.margin = max(2, max(j[3] for j in jobs) // 128)
            # Cycles bakes object by object, and each object costs a scene sync of about
            # two seconds whatever its size. So each group bakes as one joined copy, with
            # the originals hidden; the copy keeps their Lightmap UVs, so the light lands
            # in the same texels.
            for _, objs, _, _, _ in jobs:
                proxies.append(_joined_copy(objs))
                for o in objs:
                    o.hide_render = True
            _select_only(proxies)
            bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"})
        for gname, objs, img, size, furniture in jobs:
            px = _pixels(img)[::-1].copy()  # top row first
            mask = px[..., 3] > 0.5
            light = fill_holes(np.maximum(px[..., :3], 0.0), mask)
            light = fill_holes(denoise(light), mask)
            jpeg, scale = encode(light, mask)
            if gname != "site" and not furniture and mask.any():
                medians.append(float(np.median(light.mean(axis=2)[mask])))
            result.lightmaps.append(Lightmap(gname, [o.name for o in objs], jpeg, scale, size))
    finally:
        for px_ob in proxies:
            data = px_ob.data
            bpy.data.objects.remove(px_ob, do_unlink=True)
            bpy.data.meshes.remove(data)
        for _, objs, _, _, _ in jobs:
            for o in objs:
                o.hide_render = False
        for me, i, mat in reversed(swapped):
            me.materials[i] = mat
        for _, objs, img, _, _ in jobs:
            for o in objs:
                o.data.uv_layers.active = o.data.uv_layers[0]
            bpy.data.images.remove(img)
        for c in copies:
            bpy.data.materials.remove(c)
        targets.restore()
        for o in hidden:
            o.hide_render = False
        for ob in lights:
            data = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            bpy.data.lights.remove(data)
    if medians:
        result.exposure = round(float(np.clip(0.10 / max(float(np.median(medians)), 1e-3), 0.1, 4.0)), 3)
    result.seconds = round(time.perf_counter() - t0, 2)
    return result


# ---------------------------------------------------------------- encode


def fill_holes(img: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Push-pull fill: texels outside every UV island take the average of nearby island texels.

    Keeps bilinear filtering and mipmaps from pulling black into island edges.
    """
    if mask.all() or not mask.any():
        return img
    h, w, _ = img.shape
    if h < 2 or w < 2:
        return img
    m = mask.astype(np.float32)[..., None]
    h2, w2 = (h + 1) // 2, (w + 1) // 2
    pad = np.zeros((h2 * 2, w2 * 2, 3), np.float32)
    padm = np.zeros((h2 * 2, w2 * 2, 1), np.float32)
    pad[:h, :w] = img * m
    padm[:h, :w] = m
    s = pad.reshape(h2, 2, w2, 2, 3).sum(axis=(1, 3))
    c = padm.reshape(h2, 2, w2, 2, 1).sum(axis=(1, 3))
    coarse_mask = c[..., 0] > 0
    coarse = np.where(c > 0, s / np.maximum(c, 1e-6), 0.0)
    coarse = fill_holes(coarse, coarse_mask)
    up = np.repeat(np.repeat(coarse, 2, axis=0), 2, axis=1)[:h, :w]
    return np.where(mask[..., None], img, up).astype(np.float32)


def srgb_encode(x: np.ndarray) -> np.ndarray:
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(np.maximum(x, 0.0), 1 / 2.4) - 0.055)


def encode(light: np.ndarray, mask: np.ndarray | None = None, quality: int = 92) -> tuple[bytes, float]:
    """Linear light -> 8-bit JPEG with a gamma curve; returns the bytes and the scale."""
    lum = light.mean(axis=2)
    lit = lum[mask] if mask is not None else lum[lum > 1e-4]
    scale = float(np.percentile(lit, 99.8)) if lit.size else 1.0
    scale = max(scale, 1e-3)
    v = srgb_encode(np.clip(light / scale, 0.0, 1.0))
    return _jpeg(v, quality), round(scale, 5)


def _jpeg(rgb: np.ndarray, quality: int) -> bytes:
    """Write an image with Blender's own JPEG writer (no extra dependencies)."""
    import tempfile

    h, w, _ = rgb.shape
    img = bpy.data.images.new("plinth_lm_out", w, h, alpha=False)
    img.colorspace_settings.name = "Non-Color"  # store the values as given
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = rgb[::-1]
    img.pixels.foreach_set(px.ravel())
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "lm.jpg"
        sc = bpy.context.scene
        st = sc.render.image_settings
        old = (st.file_format, st.quality, st.color_mode)
        st.file_format, st.quality, st.color_mode = "JPEG", quality, "RGB"
        try:
            img.save_render(str(p), scene=sc)
        finally:
            st.file_format, st.quality, st.color_mode = old
        data = p.read_bytes()
    bpy.data.images.remove(img)
    return data


# ---------------------------------------------------------------- denoise


_oidn: Any = None
_dev: Any = None


def _oidn_lib() -> Any:
    global _oidn
    if _oidn is not None:
        return _oidn or None
    _oidn = False
    cands: list[Path] = []
    for base in Path(bpy.__file__).resolve().parents[:6]:
        for pat in ("lib/libOpenImageDenoise.so*", "lib/OpenImageDenoise.dll", "lib/libOpenImageDenoise*.dylib"):
            cands += sorted(base.glob(pat))
    for p in cands:
        try:
            lib = ctypes.CDLL(str(p), mode=getattr(ctypes, "RTLD_GLOBAL", 0))
        except OSError:
            continue
        lib.oidnNewDevice.restype = ctypes.c_void_p
        lib.oidnNewDevice.argtypes = [ctypes.c_int]
        lib.oidnCommitDevice.argtypes = [ctypes.c_void_p]
        lib.oidnNewFilter.restype = ctypes.c_void_p
        lib.oidnNewFilter.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lib.oidnSetSharedFilterImage.argtypes = [
            ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_int, *[ctypes.c_size_t] * 5,
        ]  # fmt: skip
        lib.oidnSetFilterBool.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_bool]
        lib.oidnCommitFilter.argtypes = [ctypes.c_void_p]
        lib.oidnExecuteFilter.argtypes = [ctypes.c_void_p]
        lib.oidnGetDeviceError.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_char_p)]
        lib.oidnReleaseFilter.argtypes = [ctypes.c_void_p]
        _oidn = lib
        return lib
    return None


def denoise(img: np.ndarray) -> np.ndarray:
    """Intel Open Image Denoise, the library Blender ships. Falls back to a light blur."""
    global _dev
    lib = None if os.environ.get("PLINTH_NO_OIDN") else _oidn_lib()
    if lib is None:
        return _blur(img)
    if _dev is None:
        _dev = lib.oidnNewDevice(1)  # CPU
        lib.oidnCommitDevice(_dev)
    h, w, _ = img.shape
    src = np.ascontiguousarray(img[..., :3], dtype=np.float32)
    dst = np.zeros_like(src)
    f = lib.oidnNewFilter(_dev, b"RT")
    lib.oidnSetSharedFilterImage(f, b"color", src.ctypes.data, 3, w, h, 0, 0, 0)
    lib.oidnSetSharedFilterImage(f, b"output", dst.ctypes.data, 3, w, h, 0, 0, 0)
    lib.oidnSetFilterBool(f, b"hdr", True)
    lib.oidnCommitFilter(f)
    lib.oidnExecuteFilter(f)
    err = ctypes.c_char_p()
    code = lib.oidnGetDeviceError(_dev, ctypes.byref(err))
    lib.oidnReleaseFilter(f)
    if code:
        return _blur(img)
    return dst


def _blur(img: np.ndarray) -> np.ndarray:
    out = img.copy()
    out[1:-1, 1:-1] = (img[1:-1, 1:-1] * 4 + img[:-2, 1:-1] + img[2:, 1:-1] + img[1:-1, :-2] + img[1:-1, 2:]) / 8
    return out
