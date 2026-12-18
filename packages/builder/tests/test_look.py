"""Regression checks on what a build looks like, and that a build repeats exactly.

The light baked into the lightmaps is most of what makes a room look real, so
each lightmap of a draft duplex build is compared with a stored reference by
structural similarity (SSIM, on a small greyscale copy). An intended change to
the look regenerates the references:

    PLINTH_UPDATE_REFERENCE=1 pytest packages/builder/tests/test_look.py

and the new PNGs in tests/reference/ go into the same commit, so the review
shows the change. Skipped without Blender; the references are for builds with
the photographed asset kit, so they are skipped without it too.
"""

import hashlib
import json
import os
import tempfile
from pathlib import Path

import numpy as np
import pytest

bpy = pytest.importorskip("bpy")

from plinth_builder.build import BuildOptions, build  # noqa: E402
from plinth_builder.glb import Glb  # noqa: E402
from plinth_planspec import Plan  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[3] / "examples" / "plans"
REFERENCE = Path(__file__).resolve().parent / "reference"
SIDE = 96  # compared at this size: layout and light, not noise
MIN_SSIM = 0.85
OPTS = dict(texture_size=256, lighting="baked", quality="draft")


def _duplex() -> Plan:
    return Plan.model_validate(json.loads((EXAMPLES / "demo-duplex.json").read_text()))


@pytest.fixture(scope="module")
def draft(tmp_path_factory):
    res = build(_duplex(), tmp_path_factory.mktemp("look"), BuildOptions(**OPTS))
    if not res.manifest_data["assets"]["photo"]:
        pytest.skip("asset kit not fetched (scripts/fetch_assets.py)")
    return res


def _decode(data: bytes, suffix: str) -> np.ndarray:
    """Image bytes -> float greyscale array (top row first), via Blender's image loader."""
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
        f.write(data)
    try:
        img = bpy.data.images.load(f.name)
        w, h = img.size
        px = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(px)
        bpy.data.images.remove(img)
    finally:
        os.unlink(f.name)
    rgb = px.reshape(h, w, 4)[::-1, :, :3]
    return rgb.mean(axis=2)


def _shrink(a: np.ndarray, side: int = SIDE) -> np.ndarray:
    h, w = a.shape
    ys = (np.arange(side + 1) * h) // side
    xs = (np.arange(side + 1) * w) // side
    return np.array([[a[ys[i] : ys[i + 1], xs[j] : xs[j + 1]].mean() for j in range(side)] for i in range(side)])


def _blur(a: np.ndarray, r: int = 3) -> np.ndarray:
    k = np.ones(2 * r + 1) / (2 * r + 1)
    p = np.pad(a, r, mode="edge")
    p = np.apply_along_axis(lambda v: np.convolve(v, k, "valid"), 0, p)
    return np.apply_along_axis(lambda v: np.convolve(v, k, "valid"), 1, p)


def ssim(a: np.ndarray, b: np.ndarray) -> float:
    """Mean SSIM with a box window (Wang et al. 2004 constants, values in 0..1)."""
    c1, c2 = 0.01**2, 0.03**2
    ma, mb = _blur(a), _blur(b)
    va, vb = _blur(a * a) - ma * ma, _blur(b * b) - mb * mb
    cov = _blur(a * b) - ma * mb
    s = ((2 * ma * mb + c1) * (2 * cov + c2)) / ((ma * ma + mb * mb + c1) * (va + vb + c2))
    return float(s.mean())


def _save_png(a: np.ndarray, path: Path) -> None:
    h, w = a.shape
    img = bpy.data.images.new(path.stem, w, h, alpha=False)
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., :3] = np.clip(a[::-1], 0, 1)[..., None]
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


def _lightmaps(glb_path: Path) -> dict[str, np.ndarray]:
    g = Glb.read(glb_path)
    out = {}
    for tex in g.gltf.get("textures", []):
        name = tex.get("name", "")
        if not name.startswith("lightmap_"):
            continue
        view = g.gltf["bufferViews"][g.gltf["images"][tex["source"]]["bufferView"]]
        data = bytes(g.bin[view["byteOffset"] : view["byteOffset"] + view["byteLength"]])
        out[name] = _shrink(_decode(data, ".jpg"))
    return out


def test_ssim_tells_images_apart():
    rng = np.random.default_rng(1)
    a, b = (_blur(rng.random((SIDE, SIDE)), 4) for _ in range(2))
    a, b = ((x - x.min()) / (x.max() - x.min()) for x in (a, b))  # full contrast, like a lit room
    assert ssim(a, a) == pytest.approx(1.0)
    assert ssim(a, np.clip(a * 1.02, 0, 1)) > 0.95
    assert ssim(a, b) < 0.3


def test_lightmaps_match_reference(draft):
    maps = _lightmaps(draft.glb)
    assert maps, "no lightmaps in the build"
    if os.environ.get("PLINTH_UPDATE_REFERENCE"):
        REFERENCE.mkdir(exist_ok=True)
        for name, a in maps.items():
            _save_png(a, REFERENCE / f"{name}.png")
        pytest.skip("references updated")
    missing = [n for n in maps if not (REFERENCE / f"{n}.png").exists()]
    assert not missing, f"no reference for {missing}; run with PLINTH_UPDATE_REFERENCE=1"
    scores = {n: ssim(a, _decode((REFERENCE / f"{n}.png").read_bytes(), ".png")) for n, a in maps.items()}
    low = {n: round(s, 3) for n, s in scores.items() if s < MIN_SSIM}
    assert not low, f"lightmaps differ from the reference (SSIM below {MIN_SSIM}): {low}"


def test_same_plan_gives_the_same_model(draft, tmp_path):
    again = build(_duplex(), tmp_path, BuildOptions(**OPTS))

    def digest(p: Path) -> str:
        return hashlib.sha256(p.read_bytes()).hexdigest()

    assert digest(again.glb) == digest(draft.glb)
