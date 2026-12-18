"""Batch geometry into a few meshes so the exported model draws fast on phones.

Everything is described in *plan metres*: ``x`` to the right, ``y`` down the
page, ``z`` up. Blender is right-handed with ``y`` pointing up the page, so a
plan point ``(x, y, z)`` becomes Blender ``(x, -y, z)``. Solids are built in a
right-handed local frame (along, left, up) so faces always wind outwards.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

Vec2 = tuple[float, float]
Vec3 = tuple[float, float, float]

# Box face keys: a = along the local x axis, b = the local "left" axis, z = up.
FACES = ("a-", "a+", "b-", "b+", "z-", "z+")


def to_blender(x: float, y: float, z: float = 0.0) -> Vec3:
    return (x, -y, z)


@dataclass
class Frame:
    """A right-handed frame on the plan: ``origin`` and unit ``direction``.

    Local ``a`` runs along ``direction``; local ``b`` runs to the plan-left of it
    (the side you would see on your left walking along ``direction`` on the
    page); ``z`` is up.
    """

    origin: Vec2 = (0.0, 0.0)
    direction: Vec2 = (1.0, 0.0)

    def point(self, a: float, b: float, z: float = 0.0) -> Vec3:
        dx, dy = self.direction
        lx, ly = dy, -dx  # plan-left normal (y grows down)
        x = self.origin[0] + dx * a + lx * b
        y = self.origin[1] + dy * a + ly * b
        return to_blender(x, y, z)

    @staticmethod
    def rotated(origin: Vec2, degrees_cw: float) -> Frame:
        """Frame for an item rotated clockwise on the page; local +y is its front."""
        t = math.radians(degrees_cw)
        return Frame(origin, (math.cos(t), math.sin(t)))


@dataclass
class MeshBatch:
    """Accumulates faces for one Blender object; faces carry a material key."""

    name: str
    verts: list[Vec3] = field(default_factory=list)
    faces: list[tuple[int, ...]] = field(default_factory=list)
    face_mats: list[str] = field(default_factory=list)
    smooth: list[bool] = field(default_factory=list)
    islands: list[int] = field(default_factory=list)  # faces of one closed primitive share an id; -1 = none
    _island: int = -1

    def __len__(self) -> int:
        return len(self.faces)

    # ----------------------------------------------------------- primitives
    def face(self, pts: Sequence[Vec3], mat: str, smooth: bool = False, island: int = -1) -> None:
        base = len(self.verts)
        self.verts.extend(pts)
        self.faces.append(tuple(range(base, base + len(pts))))
        self.face_mats.append(mat)
        self.smooth.append(smooth)
        self.islands.append(island)

    def _next_island(self) -> int:
        self._island += 1
        return self._island

    def box(
        self,
        frame: Frame,
        a0: float,
        a1: float,
        b0: float,
        b1: float,
        z0: float,
        z1: float,
        mat: str | dict[str, str],
        skip: Iterable[str] = (),
    ) -> None:
        """An oriented box. ``mat`` is one key or a dict of face -> key (``*`` = default)."""
        if a1 - a0 < 1e-6 or b1 - b0 < 1e-6 or z1 - z0 < 1e-6:
            return
        mats = {f: mat for f in FACES} if isinstance(mat, str) else {f: mat.get(f, mat.get("*", "")) for f in FACES}
        p = frame.point
        c = [
            p(a0, b0, z0), p(a1, b0, z0), p(a1, b1, z0), p(a0, b1, z0),
            p(a0, b0, z1), p(a1, b0, z1), p(a1, b1, z1), p(a0, b1, z1),
        ]  # fmt: skip
        quads = {
            "z-": (0, 3, 2, 1),
            "z+": (4, 5, 6, 7),
            "b-": (0, 1, 5, 4),
            "b+": (2, 3, 7, 6),
            "a-": (3, 0, 4, 7),
            "a+": (1, 2, 6, 5),
        }
        skip = set(skip)
        isl = self._next_island() if not skip else -1
        for key, q in quads.items():
            if key in skip:
                continue
            self.face([c[i] for i in q], mats[key], island=isl)

    def abox(self, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, mat: str | dict[str, str]) -> None:
        """Axis-aligned box in plan coordinates (y down the page)."""
        self.box(Frame((0.0, 0.0), (1.0, 0.0)), x0, x1, -y1, -y0, z0, z1, mat)

    def prism(
        self,
        poly: Sequence[Vec2],
        z0: float,
        z1: float,
        top: str | None,
        side: str | None,
        bottom: str | None,
    ) -> None:
        """Extrude a plan polygon. ``None`` skips that part."""
        pts = [to_blender(x, y)[:2] for x, y in poly]
        if _signed_area(pts) < 0:
            pts = pts[::-1]
        n = len(pts)
        if top:
            self.face([(x, y, z1) for x, y in pts], top)
        if bottom:
            self.face([(x, y, z0) for x, y in reversed(pts)], bottom)
        if side:
            for i in range(n):
                (xa, ya), (xb, yb) = pts[i], pts[(i + 1) % n]
                self.face([(xa, ya, z0), (xb, yb, z0), (xb, yb, z1), (xa, ya, z1)], side)

    def plane_down(self, poly: Sequence[Vec2], z: float, mat: str) -> None:
        """A one-sided horizontal face that is visible from below (ceilings)."""
        pts = [to_blender(x, y)[:2] for x, y in poly]
        if _signed_area(pts) > 0:
            pts = pts[::-1]
        self.face([(x, y, z) for x, y in pts], mat)

    def cylinder(
        self,
        frame: Frame,
        ca: float,
        cb: float,
        z0: float,
        z1: float,
        r0: float,
        mat: str,
        r1: float | None = None,
        seg: int = 12,
        cap_top: bool = True,
        cap_bottom: bool = True,
        sx: float = 1.0,
        sy: float = 1.0,
    ) -> None:
        """A (possibly tapered, possibly elliptical) cylinder standing on z0."""
        r1 = r0 if r1 is None else r1
        ring0, ring1 = [], []
        for i in range(seg):
            t = 2 * math.pi * i / seg
            ca_, sa_ = math.cos(t), math.sin(t)
            ring0.append(frame.point(ca + ca_ * r0 * sx, cb + sa_ * r0 * sy, z0))
            ring1.append(frame.point(ca + ca_ * r1 * sx, cb + sa_ * r1 * sy, z1))
        isl = self._next_island() if cap_top and cap_bottom else -1
        for i in range(seg):
            j = (i + 1) % seg
            self.face([ring0[i], ring0[j], ring1[j], ring1[i]], mat, smooth=True, island=isl)
        if cap_top and r1 > 1e-6:
            self.face(ring1, mat, island=isl)
        if cap_bottom and r0 > 1e-6:
            self.face(ring0[::-1], mat, island=isl)


def _signed_area(pts: Sequence[Vec2]) -> float:
    s = 0.0
    for i, (x0, y0) in enumerate(pts):
        x1, y1 = pts[(i + 1) % len(pts)]
        s += x0 * y1 - x1 * y0
    return s / 2
