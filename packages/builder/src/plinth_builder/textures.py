"""Small procedural textures, generated with numpy and baked into the .glb.

Blender's node-based materials (used for the original Cycles renders) do not
survive glTF export, so floor finishes are painted here as tileable images.
Each texture covers a known patch of floor (``world_size`` metres), and the
builder writes UVs in metres divided by that size, so tiles keep their real
dimensions on any floor.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

Array = np.ndarray


@dataclass(frozen=True)
class Texture:
    name: str
    pixels: Array  # (h, w, 3) float32 in 0..1, row 0 at the top
    world_size: float  # metres covered by one repeat


def _rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(seed)


def value_noise(size: int, cells: int, seed: int) -> Array:
    """Tileable value noise with smooth interpolation, in 0..1."""
    g = _rng(seed).random((cells, cells)).astype(np.float32)
    t = np.linspace(0, cells, size, endpoint=False, dtype=np.float32)
    i0 = np.floor(t).astype(int)
    f = t - i0
    f = f * f * (3 - 2 * f)
    i1 = (i0 + 1) % cells
    i0 %= cells
    a = g[np.ix_(i0, i0)]
    b = g[np.ix_(i0, i1)]
    c = g[np.ix_(i1, i0)]
    d = g[np.ix_(i1, i1)]
    fy = f[:, None]
    fx = f[None, :]
    top = a * (1 - fx) + b * fx
    bot = c * (1 - fx) + d * fx
    return top * (1 - fy) + bot * fy


def fbm(size: int, seed: int, base: int = 4, octaves: int = 5, gain: float = 0.5) -> Array:
    out = np.zeros((size, size), np.float32)
    amp, total = 1.0, 0.0
    for o in range(octaves):
        cells = base * (2**o)
        if cells > size:
            break
        out += value_noise(size, cells, seed + o * 101) * amp
        total += amp
        amp *= gain
    return out / total


def _hex(c: str) -> Array:
    c = c.lstrip("#")
    return np.array([int(c[i : i + 2], 16) / 255 for i in (0, 2, 4)], np.float32)


def _mix(a: Array, b: Array, t: Array) -> Array:
    return a[None, None, :] * (1 - t[..., None]) + b[None, None, :] * t[..., None]


def _grout(size: int, tiles: int, width_px: int) -> Array:
    """1 inside a tile, 0 on grout lines."""
    idx = np.arange(size)
    step = size / tiles
    d = np.minimum(idx % step, step - (idx % step))
    line = (d >= width_px / 2).astype(np.float32)
    return line[:, None] * line[None, :]


def marble(size: int, base: str, vein: str, tiles: int, seed: int) -> Array:
    n = fbm(size, seed, base=3, octaves=6)
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) / size
    wave = np.sin((x * 1.0 + y * 0.6) * 2 * np.pi * 2 + n * 9.0)
    veins = np.clip(1 - np.abs(wave) * 6, 0, 1) ** 2 * 0.85
    cloud = (fbm(size, seed + 7, base=2, octaves=4) - 0.5) * 0.12
    col = _mix(_hex(base), _hex(vein), veins) + cloud[..., None]
    g = _grout(size, tiles, 3)
    col = col * (0.78 + 0.22 * g[..., None])
    return np.clip(col, 0, 1)


def planks(size: int, colors: tuple[str, str], planks_across: int, seed: int) -> Array:
    rng = _rng(seed)
    rows = planks_across
    ph = size // rows
    out = np.zeros((size, size, 3), np.float32)
    c0, c1 = _hex(colors[0]), _hex(colors[1])
    grain_n = fbm(size, seed + 3, base=2, octaves=5)
    y, _x = np.mgrid[0:size, 0:size].astype(np.float32)
    for r in range(rows):
        y0, y1 = r * ph, (r + 1) * ph
        cuts = sorted({0, int(rng.integers(size // 4, size // 2)), int(rng.integers(size // 2 + 20, size - 20))})
        shift = int(rng.integers(0, size))
        for k, cx in enumerate(cuts):
            nx = cuts[k + 1] if k + 1 < len(cuts) else size
            tone = rng.random()
            base = c0 * (1 - tone) + c1 * tone
            xs = (np.arange(cx, nx) + shift) % size
            band = y[y0:y1, :][:, xs]
            grain = np.sin(band * 0.9 + grain_n[y0:y1, :][:, xs] * 18) * 0.5 + 0.5
            shade = 0.86 + 0.14 * grain
            out[y0:y1][:, xs] = base[None, None, :] * shade[..., None]
            out[y0:y1, xs[0] : xs[0] + 1] *= 0.6
        out[y0 : y0 + 1, :] *= 0.55
    return np.clip(out, 0, 1)


def tiles(size: int, color: str, grout: str, tiles_across: int, seed: int, var: float = 0.05) -> Array:
    rng = _rng(seed)
    n = tiles_across
    jitter = rng.random((n, n)).astype(np.float32) * var - var / 2
    idx = (np.arange(size) * n // size).astype(int)
    tone = jitter[np.ix_(idx, idx)]
    speck = (fbm(size, seed + 1, base=16, octaves=3) - 0.5) * 0.06
    col = _hex(color)[None, None, :] + (tone + speck)[..., None]
    g = _grout(size, n, max(2, size // 180))
    col = col * g[..., None] + _hex(grout)[None, None, :] * (1 - g[..., None])
    return np.clip(col, 0, 1)


def noise_surface(size: int, a: str, b: str, seed: int, base: int = 6) -> Array:
    n = fbm(size, seed, base=base, octaves=5)
    return np.clip(_mix(_hex(a), _hex(b), n), 0, 1)


def generate(palette: dict[str, dict], size: int = 512) -> dict[str, Texture]:
    """Build every texture a palette asks for. Keys are floor finish names."""
    spec = palette["floors"]
    out: dict[str, Texture] = {}
    m = spec["marble"]
    out["marble"] = Texture("tex_marble", marble(size, m["base"], m["vein"], 2, 11), 1.2)
    w = spec["wood"]
    out["wood"] = Texture("tex_wood", planks(size, (w["a"], w["b"]), 8, 21), 1.2)
    t = spec["tile"]
    out["tile"] = Texture("tex_tile", tiles(size, t["base"], t["grout"], 2, 31), 1.2)
    bt = spec["bath_tile"]
    out["bath_tile"] = Texture("tex_bath_tile", tiles(size, bt["base"], bt["grout"], 4, 41, 0.08), 1.2)
    st = spec["stone"]
    out["stone"] = Texture("tex_stone", tiles(size, st["base"], st["grout"], 2, 51, 0.12), 1.2)
    od = spec["outdoor"]
    out["outdoor"] = Texture("tex_outdoor", tiles(size, od["base"], od["grout"], 3, 61, 0.14), 1.2)
    out["concrete"] = Texture(
        "tex_concrete", noise_surface(size, spec["concrete"]["a"], spec["concrete"]["b"], 71), 2.0
    )
    out["carpet"] = Texture(
        "tex_carpet", noise_surface(size, spec["carpet"]["a"], spec["carpet"]["b"], 81, base=48), 1.0
    )
    out["grass"] = Texture("tex_grass", noise_surface(size, "#3d5a2a", "#6b8a3e", 91, base=10), 4.0)
    out["paving"] = Texture("tex_paving", tiles(size, "#a39a8c", "#6d665c", 4, 95, 0.12), 2.4)
    return out
