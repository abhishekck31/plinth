"""Read and write binary glTF (``.glb``) without extra dependencies.

The builder uses this to put lightmaps into the exported model after Blender
writes it: each lightmap becomes an image + texture in the same file, and
every node that uses it gets ``extras.plinth_lightmap`` (texture index) and
``extras.plinth_lightmap_scale``. Standard glTF viewers ignore these extras
and show the model as before; the Plinth viewer applies them as light maps on
``TEXCOORD_1``.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any

JSON_CHUNK = 0x4E4F534A
BIN_CHUNK = 0x004E4942


@dataclass
class Glb:
    gltf: dict[str, Any]
    bin: bytearray

    @classmethod
    def read(cls, path: Path) -> Glb:
        data = path.read_bytes()
        magic, version, length = struct.unpack_from("<4sII", data, 0)
        if magic != b"glTF" or version != 2 or length != len(data):
            raise ValueError("not a glTF 2.0 binary")
        off = 12
        gltf: dict[str, Any] | None = None
        binary = bytearray()
        while off < length:
            clen, ctype = struct.unpack_from("<II", data, off)
            body = data[off + 8 : off + 8 + clen]
            if ctype == JSON_CHUNK:
                gltf = json.loads(body)
            elif ctype == BIN_CHUNK:
                binary = bytearray(body)
            off += 8 + clen
        if gltf is None:
            raise ValueError("glb has no JSON chunk")
        return cls(gltf, binary)

    def add_image(self, data: bytes, mime: str, name: str) -> int:
        """Append an image to the binary chunk; returns its texture index."""
        g = self.gltf
        while len(self.bin) % 4:
            self.bin.append(0)
        views = g.setdefault("bufferViews", [])
        views.append({"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data)})
        self.bin += data
        images = g.setdefault("images", [])
        images.append({"bufferView": len(views) - 1, "mimeType": mime, "name": name})
        samplers = g.setdefault("samplers", [])
        lm_sampler = next((i for i, s in enumerate(samplers) if s.get("extras", {}).get("plinth") == "lightmap"), None)
        if lm_sampler is None:
            # linear, mipmapped, clamped at the atlas edge
            samplers.append({"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071,
                             "extras": {"plinth": "lightmap"}})  # fmt: skip
            lm_sampler = len(samplers) - 1
        textures = g.setdefault("textures", [])
        textures.append({"source": len(images) - 1, "sampler": lm_sampler, "name": name})
        return len(textures) - 1

    def write(self, path: Path) -> None:
        g = self.gltf
        while len(self.bin) % 4:
            self.bin.append(0)
        buffers = g.get("buffers") or [{}]
        buffers[0] = {**buffers[0], "byteLength": len(self.bin)}
        g["buffers"] = buffers  # buffer 0 is the binary chunk; others (meshopt fallback) are kept
        js = json.dumps(g, separators=(",", ":")).encode()
        js += b" " * ((4 - len(js) % 4) % 4)
        total = 12 + 8 + len(js) + 8 + len(self.bin)
        with path.open("wb") as f:
            f.write(struct.pack("<4sII", b"glTF", 2, total))
            f.write(struct.pack("<II", len(js), JSON_CHUNK))
            f.write(js)
            f.write(struct.pack("<II", len(self.bin), BIN_CHUNK))
            f.write(self.bin)


def attach_lightmaps(path: Path, maps: list[tuple[str, list[str], bytes, float]]) -> int:
    """``maps``: (group, node names, jpeg bytes, scale). Returns the number of nodes tagged."""
    glb = Glb.read(path)
    nodes = glb.gltf.get("nodes", [])
    by_name = {n.get("name"): n for n in nodes}
    tagged = 0
    for group, names, jpeg, scale in maps:
        tex = glb.add_image(jpeg, "image/jpeg", f"lightmap_{group}")
        for nm in names:
            node = by_name.get(nm)
            if node is None or "mesh" not in node:
                continue
            ex = node.setdefault("extras", {})
            ex["plinth_lightmap"] = tex
            ex["plinth_lightmap_scale"] = scale
            tagged += 1
    glb.write(path)
    return tagged
