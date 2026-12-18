"""Low-poly parametric furniture.

Each item is drawn in its own frame: origin at the centre of its footprint on
the floor, local ``x`` across its width, local ``+y`` towards its *front* (the
side you use it from), ``z`` up. Items are deliberately simple boxes and
cylinders: the viewer runs on ordinary phones, and a whole furnished house
stays well under a few hundred thousand triangles.

Fine detail that would only show in a path-traced close-up is left out on
purpose.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..mesh import Frame, MeshBatch


@dataclass
class Item:
    batch: MeshBatch
    fr: Frame

    def box(self, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, mat: str | dict[str, str]) -> None:
        self.batch.box(self.fr, x0, x1, -y1, -y0, z0, z1, mat)

    def cyl(
        self,
        cx: float,
        cy: float,
        z0: float,
        z1: float,
        r: float,
        mat: str,
        r1: float | None = None,
        seg: int = 12,
        sx: float = 1,
        sy: float = 1,
    ) -> None:
        self.batch.cylinder(self.fr, cx, -cy, z0, z1, r, mat, r1=r1, seg=seg, sx=sx, sy=sy)


Builder = Callable[[Item, float, float, float, str | None], None]

# name -> (default width, depth, height)
DEFAULT_SIZE: dict[str, tuple[float, float, float]] = {}
CATALOG: dict[str, Builder] = {}


def register(name: str, size: tuple[float, float, float]) -> Callable[[Builder], Builder]:
    def deco(fn: Builder) -> Builder:
        CATALOG[name] = fn
        DEFAULT_SIZE[name] = size
        return fn

    return deco


# Pieces the furniture kit (kit.py) combines with photographed models; not plan kinds.
PARTS: dict[str, Builder] = {}


def part(name: str) -> Callable[[Builder], Builder]:
    def deco(fn: Builder) -> Builder:
        PARTS[name] = fn
        return fn

    return deco


def place_part(
    batch: MeshBatch, name: str, position: tuple[float, float], rotation: float, size: tuple[float, float, float]
) -> None:
    w, d, h = size
    PARTS[name](Item(batch, Frame.rotated(position, rotation)), w, d, h, None)


def place(
    batch: MeshBatch,
    kind: str,
    position: tuple[float, float],
    rotation: float = 0.0,
    size: tuple[float, float, float] | None = None,
    variant: str | None = None,
) -> bool:
    fn = CATALOG.get(kind)
    if fn is None:
        return False
    w, d, h = size or DEFAULT_SIZE[kind]
    fn(Item(batch, Frame.rotated(position, rotation)), w, d, h, variant)
    return True


# ---------------------------------------------------------------- bedroom
@register("bed", (1.6, 2.1, 1.05))
def bed(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    """Upholstered bed: channel-tufted headboard, mattress, a duvet that drapes over the sides."""
    hw, hd = w / 2, d / 2
    for sx in (-1, 1):  # short legs
        for y in (-hd + 0.12, hd - 0.08):
            it.box(sx * (hw - 0.08) - 0.025, sx * (hw - 0.08) + 0.025, y - 0.025, y + 0.025, 0.0, 0.1, "wood_dark")
    it.box(-hw, hw, -hd + 0.08, hd, 0.1, 0.34, "fabric_main")  # upholstered base
    it.box(-hw + 0.04, hw - 0.04, -hd + 0.12, hd - 0.04, 0.34, 0.56, "bedding")  # mattress
    top = 0.6
    dz = -hd + 0.62  # duvet folded back here
    it.box(-hw - 0.01, hw + 0.01, dz, hd + 0.01, 0.52, top, "duvet")
    for sx in (-1, 1):  # sides hang down over the mattress
        x0 = sx * (hw + 0.01)
        it.box(min(x0, x0 + sx * 0.035), max(x0, x0 + sx * 0.035), dz, hd + 0.01, 0.3, top, "duvet")
    it.box(-hw - 0.01, hw + 0.01, hd + 0.01, hd + 0.045, 0.3, top, "duvet")
    it.box(-hw - 0.012, hw + 0.012, dz - 0.05, dz + 0.12, 0.56, top + 0.035, "duvet")  # fold
    it.box(-hw - 0.02, hw + 0.02, hd - 0.55, hd - 0.2, top, top + 0.025, "fabric_accent")  # throw
    # headboard: a frame with vertical channels
    it.box(-hw - 0.05, hw + 0.05, -hd, -hd + 0.06, 0.1, h, "fabric_main")
    n = max(4, round(w / 0.2))
    cw = (w + 0.06) / n
    for i in range(n):
        x0 = -hw - 0.03 + i * cw
        it.box(x0 + 0.006, x0 + cw - 0.006, -hd + 0.06, -hd + 0.1, 0.62, h - 0.04, "fabric_main")
    pw = (w - 0.3) / 2
    for sx in (-1, 1):
        cx = sx * (pw / 2 + 0.05)
        it.box(cx - pw / 2, cx + pw / 2, -hd + 0.14, -hd + 0.52, 0.56, 0.74, "bedding")
        it.box(cx - pw / 2 + 0.06, cx + pw / 2 - 0.06, -hd + 0.36, -hd + 0.56, 0.56, 0.68, "fabric_accent")


@register("nightstand", (0.5, 0.4, 0.5))
def nightstand(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    it.box(-w / 2, w / 2, -d / 2, d / 2, 0.12, h, "wood_dark")
    it.box(-w / 2 + 0.03, w / 2 - 0.03, -d / 2 + 0.03, d / 2 - 0.05, 0.0, 0.12, "metal_dark")
    table_lamp(it, w, d, h, variant)


@part("table_lamp")
def table_lamp(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    it.cyl(0.0, -0.03, h, h + 0.012, 0.07, "brass", seg=16)
    it.cyl(0.0, -0.03, h, h + 0.32, 0.012, "brass", seg=8)
    it.cyl(0.0, -0.03, h + 0.24, h + 0.46, 0.15, "lampshade", r1=0.11, seg=24)


@register("wardrobe", (1.8, 0.6, 2.2))
def wardrobe(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    hw, hd = w / 2, d / 2
    it.box(-hw, hw, -hd, hd - 0.02, 0.08, h, "cabinet")
    it.box(-hw + 0.03, hw - 0.03, -hd, hd - 0.05, 0.0, 0.08, "metal_dark")
    n = max(2, round(w / 0.5))
    pw = w / n
    for i in range(n):
        x0 = -hw + i * pw
        mat = "cabinet_accent" if i % 3 == 1 else "cabinet"
        it.box(x0 + 0.004, x0 + pw - 0.004, hd - 0.02, hd, 0.09, h - 0.01, mat)
        hx = x0 + (pw - 0.06 if i % 2 == 0 else 0.06)
        it.box(hx - 0.008, hx + 0.008, hd, hd + 0.025, 0.9, 1.4, "brass")


@register("dresser", (1.2, 0.45, 0.8))
def dresser(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    it.box(-w / 2, w / 2, -d / 2, d / 2, 0.1, h, "wood_light")
    it.box(-w / 2 + 0.05, w / 2 - 0.05, -d / 2, d / 2 - 0.03, 0.0, 0.1, "metal_dark")
    if variant != "no_mirror":  # set where the dresser stands under a window
        it.box(-0.35, 0.35, -d / 2, -d / 2 + 0.02, h + 0.25, h + 1.05, "mirror")


# ---------------------------------------------------------------- living
@register("sofa", (2.2, 0.92, 0.82))
def sofa(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    hw, hd = w / 2, d / 2
    arm = 0.18
    it.box(-hw + 0.1, hw - 0.1, -hd + 0.1, hd - 0.12, 0.0, 0.1, "metal_dark")
    it.box(-hw, hw, -hd, hd, 0.1, 0.4, "fabric_main")
    it.box(-hw, hw, -hd, -hd + 0.24, 0.4, h, "fabric_main")
    it.box(-hw, -hw + arm, -hd, hd, 0.4, 0.62, "fabric_main")
    it.box(hw - arm, hw, -hd, hd, 0.4, 0.62, "fabric_main")
    seats = 3 if w >= 1.9 else 2
    sw = (w - 2 * arm) / seats
    for i in range(seats):
        x0 = -hw + arm + i * sw
        it.box(x0 + 0.01, x0 + sw - 0.01, -hd + 0.24, hd - 0.02, 0.4, 0.5, "fabric_main")
    if variant == "plain":
        return
    for i, x in enumerate((-hw + arm + 0.25, hw - arm - 0.25)):
        it.box(x - 0.2, x + 0.2, -hd + 0.24, -hd + 0.36, 0.5, 0.88, "fabric_accent" if i == 0 else "fabric_warm")


@register("armchair", (0.85, 0.85, 0.8))
def armchair(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    hw, hd = w / 2, d / 2
    for sx in (-1, 1):
        for sy in (-1, 1):
            it.cyl(sx * (hw - 0.08), sy * (hd - 0.08), 0.0, 0.18, 0.025, "wood_dark", seg=6)
    it.box(-hw, hw, -hd, hd, 0.18, 0.42, "fabric_accent")
    it.box(-hw, hw, -hd, -hd + 0.18, 0.42, h, "fabric_accent")
    it.box(-hw, -hw + 0.12, -hd, hd - 0.05, 0.42, 0.6, "fabric_accent")
    it.box(hw - 0.12, hw, -hd, hd - 0.05, 0.42, 0.6, "fabric_accent")


@register("coffee_table", (1.1, 0.6, 0.4))
def coffee_table(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    it.cyl(0.0, 0.0, h - 0.04, h, 0.5, "wood_dark", seg=20, sx=w, sy=d)
    it.cyl(0.0, 0.0, 0.0, h - 0.04, 0.32, "metal_dark", seg=16, sx=w, sy=d)
    it.box(-0.2, 0.05, -0.12, 0.08, h, h + 0.05, "books")
    it.cyl(0.25, 0.0, h, h + 0.18, 0.05, "ceramic", seg=10)


@register("side_table", (0.45, 0.45, 0.55))
def side_table(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    it.cyl(0.0, 0.0, h - 0.03, h, w / 2, "wood_dark", seg=16)
    it.cyl(0.0, 0.0, 0.0, h - 0.03, 0.03, "brass", seg=8)
    it.cyl(0.0, 0.0, 0.0, 0.02, w / 3, "brass", seg=12)


@register("tv_unit", (1.9, 0.42, 0.55))
def tv_unit(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    hw, hd = w / 2, d / 2
    it.box(-hw, hw, -hd, hd, 0.2, h, "wood_light")
    it.box(-hw + 0.02, hw - 0.02, hd - 0.01, hd + 0.005, 0.22, h - 0.02, "wood_dark")
    tv_screen(it, w, d, h, variant)
    it.cyl(hw - 0.2, 0.0, h, h + 0.3, 0.07, "ceramic", seg=10)


@part("tv_screen")
def tv_screen(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    """A wall-mounted flat screen over the unit; thin bezel, black glass front."""
    hd = d / 2
    tw = min(1.45, w * 0.8)
    th = tw * 0.5625
    it.box(-tw / 2, tw / 2, -hd, -hd + 0.035, 1.0, 1.0 + th, {"*": "metal_dark", "b-": "screen"})
    it.box(-tw / 2 + 0.2, tw / 2 - 0.2, -hd - 0.01, -hd, 1.05, 1.0 + th - 0.05, "metal_dark")


@register("rug", (2.4, 1.7, 0.012))
def rug(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    it.box(-w / 2, w / 2, -d / 2, d / 2, 0.0, max(h, 0.008), "rug")


@register("bookshelf", (1.0, 0.35, 1.9))
def bookshelf(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    hw, hd = w / 2, d / 2
    it.box(-hw, hw, -hd, -hd + 0.02, 0.0, h, "wood_dark")
    for x in (-hw, hw - 0.025):
        it.box(x, x + 0.025, -hd, hd, 0.0, h, "wood_dark")
    shelves = 5
    for i in range(shelves + 1):
        z = i * (h - 0.025) / shelves
        it.box(-hw, hw, -hd, hd, z, z + 0.025, "wood_dark")
        if 0 < i < shelves:
            it.box(-hw + 0.06, -hw + 0.06 + w * 0.45, -hd + 0.04, hd - 0.05, z + 0.025, z + 0.25, "books")


@register("plant", (0.5, 0.5, 1.3))
def plant(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    r = w / 2
    ph = min(0.45, h * 0.32)
    it.cyl(0.0, 0.0, 0.0, ph, r * 0.62, "pot", r1=r * 0.78, seg=12)
    fol = h - ph
    it.cyl(0.0, 0.0, ph, ph + fol * 0.55, r * 0.55, "leaf", r1=r * 0.95, seg=9)
    it.cyl(0.04, 0.02, ph + fol * 0.5, h, r * 0.9, "leaf", r1=0.02, seg=9)


# ---------------------------------------------------------------- dining & study
def _chair(it: Item, cx: float, cy: float, facing: float) -> None:
    """Chair centred at (cx, cy) in the item's frame; ``facing`` 1 = faces +y."""
    s = 0.22
    for sx in (-1, 1):
        for sy in (-1, 1):
            it.box(
                cx + sx * s - 0.02, cx + sx * s + 0.02, cy + sy * s - 0.02, cy + sy * s + 0.02, 0.0, 0.45, "wood_dark"
            )
    it.box(cx - s - 0.02, cx + s + 0.02, cy - s - 0.02, cy + s + 0.02, 0.43, 0.48, "fabric_main")
    by = cy - facing * (s + 0.01)
    it.box(
        cx - s - 0.02, cx + s + 0.02, min(by, by - facing * 0.03), max(by, by - facing * 0.03), 0.48, 0.88, "wood_dark"
    )


@register("chair", (0.5, 0.5, 0.88))
def chair(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    _chair(it, 0.0, 0.0, 1.0)


@register("dining_table", (1.8, 0.9, 0.75))
def dining_table(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    hw, hd = w / 2, d / 2
    it.box(-hw, hw, -hd, hd, h - 0.04, h, "wood_light")
    for sx in (-1, 1):
        for sy in (-1, 1):
            it.box(
                sx * (hw - 0.08) - 0.03,
                sx * (hw - 0.08) + 0.03,
                sy * (hd - 0.08) - 0.03,
                sy * (hd - 0.08) + 0.03,
                0.0,
                h - 0.04,
                "wood_dark",
            )
    if variant == "nochairs":
        return
    seats = int(variant) if variant and variant.isdigit() else (6 if w >= 1.6 else 4)
    per_side = max(1, (seats - (2 if seats >= 6 else 0)) // 2)
    for i in range(per_side):
        x = -hw + (i + 0.5) * w / per_side
        _chair(it, x, -hd - 0.12, 1.0)
        _chair(it, x, hd + 0.12, -1.0)
    if seats >= 6:
        for sx in (-1, 1):
            it.box(sx * (hw + 0.12) - 0.22, sx * (hw + 0.12) + 0.22, -0.22, 0.22, 0.43, 0.48, "fabric_main")
    it.cyl(0.0, 0.0, h, h + 0.22, 0.07, "ceramic", seg=10)


@register("desk", (1.2, 0.6, 0.75))
def desk(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    hw, hd = w / 2, d / 2
    it.box(-hw, hw, -hd, hd, h - 0.035, h, "wood_light")
    it.box(-hw, -hw + 0.04, -hd, hd, 0.0, h - 0.035, "metal_dark")
    it.box(hw - 0.42, hw, -hd, hd, 0.0, h - 0.035, "cabinet")
    it.box(-0.28, 0.28, -hd + 0.06, -hd + 0.09, h + 0.1, h + 0.42, {"*": "metal_dark", "b-": "screen"})
    it.box(-0.04, 0.04, -hd + 0.09, -hd + 0.14, h, h + 0.12, "metal_dark")
    _chair(it, 0.0, hd + 0.3, -1.0)


# ---------------------------------------------------------------- kitchen & utility
@register("counter", (2.0, 0.6, 0.9))
def counter(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    hw, hd = w / 2, d / 2
    it.box(-hw, hw, -hd, hd - 0.06, 0.0, 0.1, "metal_dark")
    it.box(-hw, hw, -hd, hd - 0.02, 0.1, h - 0.04, "cabinet")
    it.box(-hw, hw, -hd, hd + 0.015, h - 0.04, h, "counter")
    n = max(1, round(w / 0.6))
    pw = w / n
    for i in range(n):
        x0 = -hw + i * pw
        it.box(
            x0 + 0.003,
            x0 + pw - 0.003,
            hd - 0.02,
            hd,
            0.11,
            h - 0.05,
            "cabinet_accent" if variant == "accent" else "cabinet",
        )
        it.box(x0 + 0.08, x0 + pw - 0.08, hd, hd + 0.015, h - 0.12, h - 0.1, "metal_dark")


@register("upper_cabinet", (2.0, 0.35, 0.7))
def upper_cabinet(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    z0 = 1.5
    it.box(-w / 2, w / 2, -d / 2, d / 2, z0, z0 + h, "cabinet")
    n = max(1, round(w / 0.6))
    pw = w / n
    for i in range(n):
        x0 = -w / 2 + i * pw
        it.box(x0 + 0.003, x0 + pw - 0.003, d / 2, d / 2 + 0.015, z0 + 0.01, z0 + h - 0.01, "cabinet_accent")


@register("sink", (0.75, 0.45, 0.9))
def sink(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    it.box(-w / 2, w / 2, -d / 2, d / 2, h - 0.002, h + 0.004, "appliance")
    it.cyl(0.0, -d / 2 + 0.05, h, h + 0.32, 0.018, "appliance", seg=8)
    it.box(-0.015, 0.015, -d / 2 + 0.05, -d / 2 + 0.2, h + 0.29, h + 0.32, "appliance")


@register("hob", (0.75, 0.5, 0.9))
def hob(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    it.box(-w / 2, w / 2, -d / 2, d / 2, h, h + 0.008, "screen")
    for sx in (-1, 1):
        for sy in (-1, 1):
            it.cyl(sx * w / 4, sy * d / 4, h + 0.008, h + 0.018, 0.08, "metal_dark", seg=12)
    it.box(-w / 2 - 0.05, w / 2 + 0.05, -d / 2 - 0.05, -d / 2 + 0.3, 1.65, 1.85, "appliance")


@register("fridge", (0.7, 0.7, 1.85))
def fridge(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    it.box(-w / 2, w / 2, -d / 2, d / 2, 0.0, h, "appliance")
    it.box(-w / 2 + 0.005, w / 2 - 0.005, d / 2, d / 2 + 0.004, h * 0.62, h * 0.625, "metal_dark")
    it.box(w / 2 - 0.08, w / 2 - 0.06, d / 2, d / 2 + 0.035, h * 0.3, h * 0.55, "metal_dark")


@register("washing_machine", (0.6, 0.6, 0.85))
def washing_machine(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    it.box(-w / 2, w / 2, -d / 2, d / 2, 0.0, h, "ceramic")
    it.box(-0.17, 0.17, d / 2, d / 2 + 0.02, h * 0.25, h * 0.65, "screen")


# ---------------------------------------------------------------- bath
@register("wc", (0.4, 0.68, 0.8))
def wc(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    hd = d / 2
    it.box(-w / 2 - 0.05, w / 2 + 0.05, -hd, -hd + 0.18, 0.0, h, "ceramic")
    it.cyl(0.0, 0.05, 0.0, 0.38, 0.17, "ceramic", r1=0.2, seg=14, sy=1.25)
    it.cyl(0.0, 0.05, 0.38, 0.41, 0.2, "ceramic", seg=14, sy=1.25)
    it.box(-0.04, 0.04, -hd - 0.001, -hd + 0.001, 0.95, 1.05, "appliance")


@register("vanity", (0.7, 0.48, 0.85))
def vanity(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    hw, hd = w / 2, d / 2
    it.box(-hw, hw, -hd, hd, 0.45, h - 0.04, "wood_dark")
    it.box(-hw, hw, -hd, hd + 0.01, h - 0.04, h, "counter")
    it.cyl(0.0, 0.03, h, h + 0.12, 0.2, "ceramic", r1=0.21, seg=16, sy=0.8)
    it.cyl(0.0, -hd + 0.07, h, h + 0.25, 0.015, "appliance", seg=8)
    if variant != "no_mirror":  # set where the vanity stands under a window
        it.box(-hw + 0.05, hw - 0.05, -hd, -hd + 0.02, h + 0.35, h + 1.05, "mirror")


@register("shower", (0.9, 0.9, 2.0))
def shower(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    hw, hd = w / 2, d / 2
    it.box(-hw, hw, -hd, hd, 0.0, 0.03, "stair_riser")
    it.box(-hw, hw, hd - 0.008, hd, 0.03, h, "glass")
    it.box(-hw, -hw + 0.008, -hd, hd, 0.03, h, "glass")
    it.box(-hw, hw, hd - 0.02, hd, h - 0.02, h, "metal_dark")
    it.cyl(0.0, -hd + 0.25, h + 0.05, h + 0.07, 0.12, "appliance", seg=14)
    it.box(-0.01, 0.01, -hd, -hd + 0.25, h + 0.07, h + 0.09, "appliance")


# ---------------------------------------------------------------- outdoor & misc
@register("lounge_chair", (0.65, 0.7, 0.75))
def lounge_chair(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    hw, hd = w / 2, d / 2
    it.box(-hw, hw, -hd, hd, 0.0, 0.04, "metal_dark")
    it.box(-hw + 0.03, hw - 0.03, -hd + 0.05, hd - 0.03, 0.04, 0.38, "wood_light")
    it.box(-hw + 0.03, hw - 0.03, -hd + 0.05, hd - 0.03, 0.38, 0.45, "fabric_warm")
    it.box(-hw + 0.03, hw - 0.03, -hd, -hd + 0.12, 0.45, h, "fabric_warm")


@register("pooja_unit", (1.2, 0.45, 0.9))
def pooja_unit(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    hw, hd = w / 2, d / 2
    it.box(-hw, hw, -hd, hd, 0.1, h, "teak")
    it.box(-hw + 0.04, hw - 0.04, -hd, hd - 0.04, 0.0, 0.1, "metal_dark")
    it.box(-hw, hw, -hd, -hd + 0.04, h, h + 1.0, "teak")
    it.box(-hw + 0.1, hw - 0.1, -hd + 0.04, -hd + 0.06, h + 0.15, h + 0.85, "brass")
    for x in (-hw + 0.2, hw - 0.2):
        it.cyl(x, 0.0, h, h + 0.04, 0.06, "brass", seg=10)
        it.cyl(x, 0.0, h + 0.04, h + 0.3, 0.012, "brass", seg=6)


@register("shelf", (1.5, 0.4, 2.0))
def shelf(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    for i in range(5):
        z = i * (h - 0.03) / 4
        it.box(-w / 2, w / 2, -d / 2, d / 2, z, z + 0.03, "metal_dark")
    for x in (-w / 2, w / 2 - 0.03):
        it.box(x, x + 0.03, -d / 2, d / 2, 0.0, h, "metal_dark")


@register("car", (1.8, 4.3, 1.45))
def car(it: Item, w: float, d: float, h: float, variant: str | None) -> None:
    hw, hd = w / 2, d / 2
    it.box(-hw, hw, -hd, hd, 0.3, 0.85, "fabric_accent")
    it.box(-hw + 0.12, hw - 0.12, -hd + 1.1, hd - 0.9, 0.85, h, {"*": "glass", "z+": "fabric_accent"})
    for sx in (-1, 1):
        x0, x1 = (hw - 0.22, hw + 0.01) if sx > 0 else (-hw - 0.01, -hw + 0.22)
        for sy in (-1, 1):
            cy = sy * (hd - 0.75)
            it.box(x0, x1, cy - 0.32, cy + 0.32, 0.0, 0.64, "metal_dark")
