"""End-to-end build with Blender (skipped when bpy is not installed)."""

import json
import struct
from pathlib import Path

import pytest

bpy = pytest.importorskip("bpy")

from plinth_builder.build import BuildError, BuildOptions, build  # noqa: E402
from plinth_planspec import Plan  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[3] / "examples" / "plans"


def read_glb(path: Path) -> dict:
    data = path.read_bytes()
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    assert magic == b"glTF" and version == 2 and length == len(data)
    chunk_len, chunk_type = struct.unpack_from("<I4s", data, 12)
    assert chunk_type == b"JSON"
    return json.loads(data[20 : 20 + chunk_len])


@pytest.fixture(scope="module")
def duplex_build(tmp_path_factory):
    plan = Plan.model_validate(json.loads((EXAMPLES / "demo-duplex.json").read_text()))
    out = tmp_path_factory.mktemp("duplex")
    # a quick, coarse bake: the light is checked here, not its looks
    return build(plan, out, BuildOptions(texture_size=256, lighting="baked", quality="draft"))


def test_outputs_exist_and_are_small(duplex_build):
    m = duplex_build.manifest_data
    assert m["stats"]["furniture_items"] > 10
    if m["assets"]["photo"]:
        # the photographed kit: scanned furniture and real textures make it heavier
        assert duplex_build.glb.stat().st_size < 12_000_000
        assert m["stats"]["triangles"] < 200_000
    else:
        assert duplex_build.glb.stat().st_size < 3_000_000
        assert m["stats"]["triangles"] < 100_000


def test_procedural_build_stays_small(tmp_path):
    plan = Plan.model_validate(json.loads((EXAMPLES / "demo-duplex.json").read_text()))
    res = build(plan, tmp_path, BuildOptions(texture_size=256, lighting="live", photo_assets=False))
    assert res.glb.stat().st_size < 3_000_000
    m = res.manifest_data
    assert m["stats"]["triangles"] < 100_000
    assert m["stats"]["furniture_items"] > 10
    assert m["assets"]["photo"] is False


def test_scene_graph_carries_levels_and_kinds(duplex_build):
    gltf = read_glb(duplex_build.glb)
    extras = [n.get("extras", {}) for n in gltf["nodes"]]
    levels = {e["plinth_level"] for e in extras if e.get("plinth_kind") == "level"}
    assert levels == {"GF", "F1"}
    kinds = {e.get("plinth_kind") for e in extras}
    assert {"walls", "floors", "ceiling", "glass", "doors", "stairs", "furniture", "site"} <= kinds
    # the upper level is lifted to its elevation (glTF y is up)
    f1 = next(
        n
        for n in gltf["nodes"]
        if n.get("extras", {}).get("plinth_level") == "F1" and n["extras"].get("plinth_kind") == "level"
    )
    assert f1["translation"][1] == pytest.approx(3.15)


def test_manifest_rooms_and_spawn(duplex_build):
    m = duplex_build.manifest_data
    names = {r["name"] for r in m["rooms"]}
    assert {"Living", "Kitchen", "Master bedroom"} <= names
    assert m["spawn"]["level"] == "GF"
    x0, _, z0 = m["bounds"]["min"]
    x1, _, z1 = m["bounds"]["max"]
    sx, _, sz = m["spawn"]["position"]
    assert x0 < sx < x1 and z0 < sz < z1


def test_manifest_lists_stairs_with_absolute_heights(duplex_build):
    stairs = duplex_build.manifest_data["stairs"]
    assert len(stairs) == 1
    s = stairs[0]
    assert s["level"] == "GF" and s["width"] == pytest.approx(1.0)
    assert s["start"][1] == pytest.approx(0.0)
    assert s["end"][1] == pytest.approx(3.15)


def test_feet_sample_builds(tmp_path):
    plan = Plan.model_validate(json.loads((EXAMPLES / "sample-bungalow-ft.json").read_text()))
    res = build(plan, tmp_path, BuildOptions(texture_size=256, furniture=False, lighting="live"))
    assert res.manifest_data["stats"]["furniture_items"] == 0
    assert read_glb(res.glb)["asset"]["version"] == "2.0"


def test_invalid_plan_is_refused(tmp_path):
    data = json.loads((EXAMPLES / "demo-duplex.json").read_text())
    data["levels"][0]["walls"][0]["openings"] = [{"id": "x", "type": "window", "offset": 99, "width": 1}]
    with pytest.raises(BuildError):
        build(Plan.model_validate(data), tmp_path)


def test_baked_lightmaps_ride_in_the_glb(duplex_build):
    m = duplex_build.manifest_data["lighting"]
    assert m["mode"] == "baked" and m["quality"] == "draft"
    groups = {lm["group"] for lm in m["lightmaps"]}
    assert {"GF", "F1", "site"} <= groups
    if duplex_build.manifest_data["stats"]["furniture_items"]:
        # furniture bakes into atlases of its own so its many small UV islands don't crowd the rooms
        assert {"GF-furniture", "F1-furniture"} <= groups
    assert 0.1 <= m["exposure"] <= 4.0
    g = read_glb(duplex_build.glb)
    lit = [n for n in g["nodes"] if "plinth_lightmap" in n.get("extras", {})]
    assert lit, "no node carries a lightmap"
    for n in lit:
        tex = g["textures"][n["extras"]["plinth_lightmap"]]
        assert g["images"][tex["source"]]["mimeType"] == "image/jpeg"
        assert n["extras"]["plinth_lightmap_scale"] > 0
        prims = g["meshes"][n["mesh"]]["primitives"] if "mesh" in n else []
        assert all("TEXCOORD_1" in p["attributes"] for p in prims)
    # glass is never baked, it stays see-through
    glass = [n for n in g["nodes"] if n.get("extras", {}).get("plinth_kind") == "glass"]
    assert all("plinth_lightmap" not in n.get("extras", {}) for n in glass)


def test_live_lighting_skips_the_bake(tmp_path):
    plan = Plan.model_validate(json.loads((EXAMPLES / "demo-duplex.json").read_text()))
    res = build(plan, tmp_path, BuildOptions(texture_size=256, furniture=False, lighting="live"))
    assert res.manifest_data["lighting"] == {"mode": "live"}
    g = read_glb(res.glb)
    assert not any("plinth_lightmap" in n.get("extras", {}) for n in g["nodes"])
