"""Style presets: every material the builder uses, as plain PBR values.

A material is ``{"color": hex, "rough": 0..1, "metal": 0..1}`` plus optional
``"alpha"`` (glass) or ``"texture"`` (a floor finish from ``textures.py``).
Plans can override wall colours and the accent through ``plan.style``.
"""

from __future__ import annotations

import copy
from typing import Any

Mat = dict[str, Any]

_BASE: dict[str, Any] = {
    "materials": {
        "wall_int": {"color": "#e8e2d8", "rough": 0.9},
        "wall_ext": {"color": "#d9cbb5", "rough": 0.92},
        "wall_cap": {"color": "#3a3631", "rough": 0.95},
        "parapet": {"color": "#d9cbb5", "rough": 0.92},
        "slab": {"color": "#bdb7ad", "rough": 0.95},
        "ceiling": {"color": "#f3f1ec", "rough": 0.95},
        "roof": {"color": "#b8b2a7", "rough": 0.95},
        "column": {"color": "#d9cbb5", "rough": 0.9},
        "frame": {"color": "#2b2b2d", "rough": 0.4, "metal": 0.6},
        "glass": {"color": "#cfe3e6", "rough": 0.05, "alpha": 0.22},
        "sill": {"color": "#2a2928", "rough": 0.35},
        "door": {"color": "#8a5a36", "rough": 0.5},
        "door_frame": {"color": "#5b3a22", "rough": 0.55},
        "teak": {"color": "#7a4a24", "rough": 0.45},
        "handle": {"color": "#b8b5ae", "rough": 0.3, "metal": 1.0},
        "wood_light": {"color": "#b08a62", "rough": 0.55},
        "wood_dark": {"color": "#4e3423", "rough": 0.5},
        "fabric_main": {"color": "#a89a86", "rough": 0.95},
        "fabric_accent": {"color": "#2f5156", "rough": 0.95},
        "fabric_warm": {"color": "#9a5a32", "rough": 0.95},
        "bedding": {"color": "#efece6", "rough": 0.95},
        "metal_dark": {"color": "#1d1d1f", "rough": 0.45, "metal": 0.8},
        "brass": {"color": "#c09a5a", "rough": 0.3, "metal": 1.0},
        "ceramic": {"color": "#f4f3f0", "rough": 0.15},
        "counter": {"color": "#e3dfd8", "rough": 0.25},
        "cabinet": {"color": "#d8d1c5", "rough": 0.45},
        "cabinet_accent": {"color": "#5d6b5a", "rough": 0.5},
        "appliance": {"color": "#a7a9ac", "rough": 0.3, "metal": 0.9},
        "screen": {"color": "#0b0b0c", "rough": 0.1},
        "leaf": {"color": "#3d6b34", "rough": 0.7},
        "pot": {"color": "#a46a4a", "rough": 0.85},
        "rug": {"color": "#8c8175", "rough": 1.0},
        "mirror": {"color": "#dfe4e6", "rough": 0.03, "metal": 1.0},
        "stair_tread": {"color": "#7b4f2c", "rough": 0.45},
        "stair_riser": {"color": "#c9c2b6", "rough": 0.6},
        "books": {"color": "#7a3b2e", "rough": 0.8},
        "ground_grass": {"texture": "grass", "color": "#ffffff", "rough": 1.0},
        "ground_paving": {"texture": "paving", "color": "#ffffff", "rough": 0.9},
    },
    "floors": {
        "marble": {"base": "#e9e5de", "vein": "#9a948b"},
        "wood": {"a": "#9c6b43", "b": "#b98b5e"},
        "tile": {"base": "#d9d6cf", "grout": "#a9a59c"},
        "bath_tile": {"base": "#8d8c88", "grout": "#5f5e5b"},
        "stone": {"base": "#b3aa9b", "grout": "#857d70"},
        "outdoor": {"base": "#b08e72", "grout": "#7d6552"},
        "concrete": {"a": "#8f8c87", "b": "#b4b0a9"},
        "carpet": {"a": "#7d766d", "b": "#968e84"},
    },
}

_PRESETS: dict[str, dict[str, Any]] = {
    "warm-modern": {},
    "minimal": {
        "materials": {
            "wall_int": {"color": "#f2f1ee"},
            "wall_ext": {"color": "#ecebe7"},
            "parapet": {"color": "#ecebe7"},
            "column": {"color": "#ecebe7"},
            "door": {"color": "#d9d4cb"},
            "door_frame": {"color": "#c9c2b6"},
            "wood_light": {"color": "#d1b893"},
            "fabric_main": {"color": "#cfcac2"},
            "fabric_accent": {"color": "#47494c"},
            "cabinet": {"color": "#f1efeb"},
            "cabinet_accent": {"color": "#d8d4cc"},
        },
        "floors": {"wood": {"a": "#c8a77f", "b": "#d9bd98"}, "marble": {"base": "#f2f0ec", "vein": "#b9b5ae"}},
    },
    "earthy": {
        "materials": {
            "wall_int": {"color": "#e4d6c1"},
            "wall_ext": {"color": "#b5764c"},
            "parapet": {"color": "#b5764c"},
            "column": {"color": "#b5764c"},
            "fabric_main": {"color": "#8a6a48"},
            "fabric_accent": {"color": "#6b7d4f"},
            "cabinet": {"color": "#b89a72"},
            "cabinet_accent": {"color": "#7b5b3d"},
        },
        "floors": {"tile": {"base": "#b9805b", "grout": "#8a5a3b"}, "marble": {"base": "#e5d7c0", "vein": "#a38963"}},
    },
    "monochrome": {
        "materials": {
            "wall_int": {"color": "#e9e9e8"},
            "wall_ext": {"color": "#5b5d60"},
            "parapet": {"color": "#5b5d60"},
            "column": {"color": "#3e4043"},
            "door": {"color": "#2c2d2f"},
            "door_frame": {"color": "#1d1e20"},
            "wood_light": {"color": "#8d8a85"},
            "fabric_main": {"color": "#6f7174"},
            "fabric_accent": {"color": "#c9a46a"},
            "cabinet": {"color": "#2f3033"},
        },
        "floors": {"wood": {"a": "#5d554d", "b": "#74695e"}, "marble": {"base": "#dcdcdc", "vein": "#5a5a5a"}},
    },
}


def palette_for(preset: str, overrides: dict[str, str | None] | None = None) -> dict[str, Any]:
    pal = copy.deepcopy(_BASE)
    extra = _PRESETS.get(preset, {})
    for group in ("materials", "floors"):
        for key, val in extra.get(group, {}).items():
            pal[group].setdefault(key, {}).update(val)
    o = overrides or {}
    if o.get("wall_interior"):
        pal["materials"]["wall_int"]["color"] = o["wall_interior"]
    if o.get("wall_exterior"):
        for k in ("wall_ext", "parapet", "column"):
            pal["materials"][k]["color"] = o["wall_exterior"]
    if o.get("accent"):
        pal["materials"]["fabric_accent"]["color"] = o["accent"]
        pal["materials"]["cabinet_accent"]["color"] = o["accent"]
    if o.get("trim"):
        pal["materials"]["door_frame"]["color"] = o["trim"]
        pal["materials"]["frame"]["color"] = o["trim"]
    for finish in pal["floors"]:
        pal["materials"][f"floor_{finish}"] = {
            "texture": finish,
            "color": "#ffffff",
            "rough": _FLOOR_ROUGH.get(finish, 0.6),
        }
    return pal


_FLOOR_ROUGH = {
    "marble": 0.18,
    "wood": 0.5,
    "tile": 0.35,
    "bath_tile": 0.6,
    "stone": 0.75,
    "outdoor": 0.85,
    "concrete": 0.9,
    "carpet": 1.0,
}


def preset_names() -> list[str]:
    return list(_PRESETS)
