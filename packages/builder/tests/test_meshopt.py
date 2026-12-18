"""meshopt.py: compressing a hand-made glTF loses nothing (needs Blender's meshoptimizer library)."""

import json
import struct

import numpy as np
import pytest

pytest.importorskip("bpy")

from plinth_builder import meshopt
from plinth_builder.glb import Glb, attach_lightmaps

if not meshopt.available():
    pytest.skip("this Blender build has no meshoptimizer library", allow_module_level=True)


def grid_glb(path, n=12):
    """An n x n grid of quads: positions, normals, UVs and uint16 indices, one view each."""
    xs, ys = np.meshgrid(np.linspace(0, 3, n + 1), np.linspace(0, 2, n + 1))
    pos = np.stack([xs.ravel(), np.sin(xs.ravel()) * 0.1, ys.ravel()], 1).astype(np.float32)
    nrm = np.tile(np.array([[0, 1, 0]], np.float32), (len(pos), 1))
    uv = (pos[:, [0, 2]] / 3).astype(np.float32)
    quads = [(r * (n + 1) + c, r * (n + 1) + c + 1, (r + 1) * (n + 1) + c + 1, (r + 1) * (n + 1) + c)
             for r in range(n) for c in range(n)]  # fmt: skip
    idx = np.array([[a, b, c, a, c, d] for a, b, c, d in quads], np.uint16).ravel()
    blobs = [pos.tobytes(), nrm.tobytes(), uv.tobytes(), idx.tobytes()]
    views, off = [], 0
    for b in blobs:
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(b)})
        off += len(b) + (-len(b) % 4)
    binary = b"".join(b + b"\x00" * (-len(b) % 4) for b in blobs)
    gltf = {
        "asset": {"version": "2.0"},
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "Grid", "mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2}, "indices": 3}]}],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": len(pos),
                "type": "VEC3",
                "min": pos.min(0).tolist(),
                "max": pos.max(0).tolist(),
            },
            {"bufferView": 1, "componentType": 5126, "count": len(pos), "type": "VEC3"},
            {"bufferView": 2, "componentType": 5126, "count": len(pos), "type": "VEC2"},
            {"bufferView": 3, "componentType": 5123, "count": len(idx), "type": "SCALAR"},
        ],
        "bufferViews": views,
        "buffers": [{"byteLength": len(binary)}],
    }
    js = json.dumps(gltf).encode()
    js += b" " * (-len(js) % 4)
    body = struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(binary), 0x004E4942) + binary
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body)
    return blobs


def triangles(raw: bytes) -> list[tuple[int, int, int]]:
    """Triangles with each one rotated to start at its smallest index (winding kept)."""
    tri = np.frombuffer(raw, np.uint16).reshape(-1, 3).tolist()
    return [tuple(t[t.index(min(t)) :] + t[: t.index(min(t))]) for t in tri]


def test_compress_is_lossless_and_marks_the_extension(tmp_path):
    p = tmp_path / "grid.glb"
    blobs = grid_glb(p)
    attach_lightmaps(p, [("GF", ["Grid"], b"\xff\xd8lightmap\xff\xd9", 1.0)])
    before, after = meshopt.compress(p)
    assert after < before
    g = Glb.read(p)
    assert "EXT_meshopt_compression" in g.gltf["extensionsRequired"]
    assert g.gltf["buffers"][1]["extensions"]["EXT_meshopt_compression"]["fallback"] is True
    for vi in range(3):
        assert meshopt.decode_view(g, vi) == blobs[vi]
    assert triangles(meshopt.decode_view(g, 3)) == triangles(blobs[3])
    # the lightmap image is stored as it was
    img = g.gltf["images"][0]
    assert meshopt.decode_view(g, img["bufferView"]) == b"\xff\xd8lightmap\xff\xd9"


def test_compress_is_deterministic_and_runs_once(tmp_path):
    a, b = tmp_path / "a.glb", tmp_path / "b.glb"
    grid_glb(a)
    grid_glb(b)
    meshopt.compress(a)
    meshopt.compress(b)
    assert a.read_bytes() == b.read_bytes()
    assert meshopt.compress(a) is None  # already compressed: left alone
