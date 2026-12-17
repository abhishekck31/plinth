"""glb.py is pure Python: build a tiny glTF by hand and attach a lightmap."""

import json
import struct

from plinth_builder.glb import Glb, attach_lightmaps


def tiny_glb(path):
    gltf = {
        "asset": {"version": "2.0"},
        "scenes": [{"nodes": [0, 1]}],
        "nodes": [{"name": "Wall", "mesh": 0}, {"name": "Floor", "mesh": 0, "extras": {"plinth_kind": "floors"}}],
        "meshes": [{"primitives": []}],
        "buffers": [{"byteLength": 4}],
    }
    js = json.dumps(gltf).encode()
    js += b" " * (-len(js) % 4)
    binary = b"\x00" * 4
    body = struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(binary), 0x004E4942) + binary
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body)


def test_attach_lightmaps_tags_nodes_and_keeps_extras(tmp_path):
    p = tmp_path / "m.glb"
    tiny_glb(p)
    jpeg = b"\xff\xd8fakejpeg\xff\xd9"
    attach_lightmaps(p, [("GF", ["Wall", "Floor"], jpeg, 1.5)])
    g = Glb.read(p)
    assert g.gltf["buffers"][0]["byteLength"] == len(g.bin)
    tex = g.gltf["textures"][0]
    img = g.gltf["images"][tex["source"]]
    view = g.gltf["bufferViews"][img["bufferView"]]
    assert bytes(g.bin[view["byteOffset"] : view["byteOffset"] + view["byteLength"]]) == jpeg
    for n in g.gltf["nodes"]:
        assert n["extras"]["plinth_lightmap"] == 0
        assert n["extras"]["plinth_lightmap_scale"] == 1.5
    assert g.gltf["nodes"][1]["extras"]["plinth_kind"] == "floors"
