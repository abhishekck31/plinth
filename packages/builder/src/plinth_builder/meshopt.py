"""Lossless geometry compression for ``model.glb`` (``EXT_meshopt_compression``).

Blender's Python module ships the meshoptimizer library beside its other
shared libraries, so the builder can call it directly with ctypes and needs no
extra dependency. Every vertex attribute and triangle index buffer is encoded
as it is: nothing is quantized and no vertex moves, so the decoded model is the
one Blender exported (the index coder may start a triangle at another of its
corners, keeping its winding), and the same input still gives the same file.

The compressed data sits in the GLB's own binary chunk. A second buffer,
marked as the extension's fallback, gives the decoded size and holds no data,
so the extension is listed as required: a viewer must have a meshopt decoder
(three.js and Babylon.js do; the Plinth viewer passes three's).
"""

from __future__ import annotations

import ctypes
import sys
from functools import cache
from pathlib import Path
from typing import Any

from .glb import Glb

EXT = "EXT_meshopt_compression"
ELEMENT_BYTES = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
COMPONENT_BYTES = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
TRIANGLES = 4
VERTEX_VERSION = 1  # meshoptimizer 0.23+ decoders, three.js r170+ included
VERTEX_LEVEL = 3


def _library_names() -> list[str]:
    if sys.platform == "win32":
        return ["meshoptimizer.dll"]
    if sys.platform == "darwin":
        return ["libmeshoptimizer.dylib"]
    return ["libmeshoptimizer.so"]


@cache
def _lib() -> ctypes.CDLL | None:
    try:
        import bpy
    except ImportError:
        return None
    # bpy.__file__ is deep inside the module (``bpy/<version>/scripts/modules/bpy``);
    # the shared libraries sit in ``bpy/lib`` a few levels up
    here = Path(bpy.__file__).resolve()
    for folder in [d / sub for d in here.parents[:6] for sub in ("lib", "")]:
        for name in _library_names():
            p = folder / name
            if p.is_file():
                lib = ctypes.CDLL(str(p))
                _declare(lib)
                return lib
    return None


def _declare(lib: ctypes.CDLL) -> None:
    sz, vp, i = ctypes.c_size_t, ctypes.c_void_p, ctypes.c_int
    lib.meshopt_encodeVertexBufferBound.restype = sz
    lib.meshopt_encodeVertexBufferBound.argtypes = [sz, sz]
    lib.meshopt_encodeVertexBufferLevel.restype = sz
    lib.meshopt_encodeVertexBufferLevel.argtypes = [vp, sz, vp, sz, sz, i, i]
    lib.meshopt_encodeIndexBufferBound.restype = sz
    lib.meshopt_encodeIndexBufferBound.argtypes = [sz, sz]
    lib.meshopt_encodeIndexBuffer.restype = sz
    lib.meshopt_encodeIndexBuffer.argtypes = [vp, sz, vp, sz]
    lib.meshopt_encodeIndexVersion.restype = None
    lib.meshopt_encodeIndexVersion.argtypes = [i]
    lib.meshopt_decodeVertexBuffer.restype = i
    lib.meshopt_decodeVertexBuffer.argtypes = [vp, sz, sz, vp, sz]
    lib.meshopt_decodeIndexBuffer.restype = i
    lib.meshopt_decodeIndexBuffer.argtypes = [vp, sz, sz, vp, sz]


def available() -> bool:
    return _lib() is not None


def _encode_vertices(lib: ctypes.CDLL, raw: bytes, count: int, stride: int) -> bytes:
    cap = lib.meshopt_encodeVertexBufferBound(count, stride)
    out = ctypes.create_string_buffer(cap)
    n = lib.meshopt_encodeVertexBufferLevel(out, cap, raw, count, stride, VERTEX_LEVEL, VERTEX_VERSION)
    if n == 0:
        raise RuntimeError("meshopt vertex encoding failed")
    return out.raw[:n]


def _encode_indices(lib: ctypes.CDLL, raw: bytes, index_bytes: int) -> bytes:
    src = memoryview(raw).cast("H" if index_bytes == 2 else "I")
    idx = (ctypes.c_uint32 * len(src))(*src)
    cap = lib.meshopt_encodeIndexBufferBound(len(src), (max(src) + 1) if len(src) else 0)
    out = ctypes.create_string_buffer(cap)
    lib.meshopt_encodeIndexVersion(1)
    n = lib.meshopt_encodeIndexBuffer(out, cap, idx, len(src))
    if n == 0:
        raise RuntimeError("meshopt index encoding failed")
    return out.raw[:n]


def decode_view(glb: Glb, view_index: int) -> bytes:
    """The decoded bytes of a bufferView (compressed or not); used by tests."""
    view = glb.gltf["bufferViews"][view_index]
    ext = view.get("extensions", {}).get(EXT)
    if ext is None:
        off = view.get("byteOffset", 0)
        return bytes(glb.bin[off : off + view["byteLength"]])
    lib = _lib()
    if lib is None:
        raise RuntimeError("meshoptimizer library not found")
    src = bytes(glb.bin[ext.get("byteOffset", 0) : ext.get("byteOffset", 0) + ext["byteLength"]])
    out = ctypes.create_string_buffer(ext["count"] * ext["byteStride"])
    decode = lib.meshopt_decodeVertexBuffer if ext["mode"] == "ATTRIBUTES" else lib.meshopt_decodeIndexBuffer
    if decode(out, ext["count"], ext["byteStride"], src, len(src)) != 0:
        raise RuntimeError("meshopt decoding failed")
    return out.raw


def _plan(g: dict[str, Any]) -> dict[int, tuple[str, int, int]]:
    """bufferView index -> (mode, count, byte stride) for views that can be compressed.

    Only views read by exactly one accessor that covers them tightly, from a
    triangle-list primitive, are picked; anything else is left as it is.
    """
    accessors = g.get("accessors", [])
    views = g.get("bufferViews", [])
    readers: dict[int, int] = {}
    for a in accessors:
        if "bufferView" in a:
            readers[a["bufferView"]] = readers.get(a["bufferView"], 0) + 1
    picks: dict[int, tuple[str, int, int]] = {}
    bad: set[int] = set()

    def consider(ai: int, mode: str) -> None:
        a = accessors[ai]
        vi = a.get("bufferView")
        if vi is None or "sparse" in a or readers.get(vi) != 1 or a.get("byteOffset", 0) != 0:
            if vi is not None:
                bad.add(vi)
            return
        size = COMPONENT_BYTES[a["componentType"]] * ELEMENT_BYTES[a["type"]]
        view = views[vi]
        stride = view.get("byteStride", size)
        ok = stride == size and a["count"] * size == view["byteLength"]
        if mode == "ATTRIBUTES":
            ok = ok and size % 4 == 0 and size <= 256
        else:
            ok = ok and a["type"] == "SCALAR" and size in (2, 4) and a["count"] % 3 == 0
        if not ok:
            bad.add(vi)
            return
        picks[vi] = (mode, a["count"], size)

    for mesh in g.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if prim.get("mode", TRIANGLES) != TRIANGLES or "targets" in prim:
                for ai in [*prim.get("attributes", {}).values(), prim.get("indices")]:
                    if ai is not None and "bufferView" in accessors[ai]:
                        bad.add(accessors[ai]["bufferView"])
                continue
            for ai in prim.get("attributes", {}).values():
                consider(ai, "ATTRIBUTES")
            if "indices" in prim:
                consider(prim["indices"], "TRIANGLES")
    return {vi: p for vi, p in picks.items() if vi not in bad}


def compress(path: Path) -> tuple[int, int] | None:
    """Compress ``path`` in place. Returns (bytes before, bytes after), or None
    when the library is missing or nothing could be compressed."""
    lib = _lib()
    if lib is None:
        return None
    before = path.stat().st_size
    glb = Glb.read(path)
    g = glb.gltf
    if EXT in g.get("extensionsUsed", []) or len(g.get("buffers", [])) > 1:
        return None
    picks = _plan(g)
    if not picks:
        return None

    new_bin = bytearray()
    fallback_size = 0

    def align(buf: bytearray) -> None:
        while len(buf) % 4:
            buf.append(0)

    for vi, view in enumerate(g["bufferViews"]):
        off = view.get("byteOffset", 0)
        raw = bytes(glb.bin[off : off + view["byteLength"]])
        if vi not in picks:
            align(new_bin)
            view["byteOffset"] = len(new_bin)
            new_bin += raw
            continue
        mode, count, stride = picks[vi]
        data = _encode_vertices(lib, raw, count, stride) if mode == "ATTRIBUTES" else _encode_indices(lib, raw, stride)
        align(new_bin)
        ext: dict[str, Any] = {
            "buffer": 0,
            "byteOffset": len(new_bin),
            "byteLength": len(data),
            "byteStride": stride,
            "count": count,
            "mode": mode,
        }
        new_bin += data
        fallback_size = (fallback_size + 3) & ~3
        view["buffer"] = 1
        view["byteOffset"] = fallback_size
        if mode == "ATTRIBUTES":
            view["byteStride"] = stride
        fallback_size += view["byteLength"]
        view.setdefault("extensions", {})[EXT] = ext

    glb.bin = new_bin
    g["buffers"] = [
        {"byteLength": len(new_bin)},
        {"byteLength": fallback_size, "extensions": {EXT: {"fallback": True}}},
    ]
    for key in ("extensionsUsed", "extensionsRequired"):
        names = g.setdefault(key, [])
        if EXT not in names:
            names.append(EXT)
    glb.write(path)
    return before, path.stat().st_size


def decompress(src: Path, dst: Path) -> None:
    """Write ``src`` without ``EXT_meshopt_compression``, for tools that can't decode it
    (Blender's own glTF importer, in the PyPI ``bpy`` build)."""
    glb = Glb.read(src)
    g = glb.gltf
    new_bin = bytearray()
    for vi, view in enumerate(g.get("bufferViews", [])):
        data = decode_view(glb, vi)
        while len(new_bin) % 4:
            new_bin.append(0)
        view.pop("extensions", None)
        view["buffer"] = 0
        view["byteOffset"] = len(new_bin)
        view["byteLength"] = len(data)
        new_bin += data
    glb.bin = new_bin
    g["buffers"] = [{"byteLength": len(new_bin)}]
    for key in ("extensionsUsed", "extensionsRequired"):
        if EXT in g.get(key, []):
            g[key].remove(EXT)
        if key in g and not g[key]:
            del g[key]
    glb.write(dst)
