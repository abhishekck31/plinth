"""Find the photographed CC0 assets pinned in ``assets/assets.lock.json``.

The files are downloaded by ``scripts/fetch_assets.py`` (hash-checked) into
``assets/cache`` or ``$PLINTH_ASSETS_DIR``. Nothing here needs Blender. When
the files are missing, callers fall back to procedural textures and furniture,
so a build never fails for lack of assets; it just looks less real.
"""

from __future__ import annotations

import functools
import json
import os
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve()


def _repo_assets() -> Path | None:
    for parent in _HERE.parents:
        lock = parent / "assets" / "assets.lock.json"
        if lock.is_file():
            return parent / "assets"
    return None


@functools.cache
def lock() -> dict[str, Any]:
    root = _repo_assets()
    env = os.environ.get("PLINTH_ASSETS_LOCK")
    path = Path(env) if env else (root / "assets.lock.json" if root else None)
    if path is None or not path.is_file():
        return {}
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def cache_dir() -> Path | None:
    env = os.environ.get("PLINTH_ASSETS_DIR")
    if env:
        return Path(env)
    root = _repo_assets()
    return root / "cache" if root else None


def enabled() -> bool:
    return os.environ.get("PLINTH_NO_ASSETS", "") in ("", "0")


def _files(kind: str, name: str) -> dict[str, Path] | None:
    if not enabled():
        return None
    item = lock().get(kind, {}).get(name)
    base = cache_dir()
    if item is None or base is None:
        return None
    out: dict[str, Path] = {}
    for key, f in item["files"].items():
        p = base / kind / name / (f.get("path") or f"{key}{Path(f['url']).suffix}")
        if not p.is_file() or p.stat().st_size != f["bytes"]:
            return None
        out[key] = p
    return out


def texture(name: str) -> dict[str, Path] | None:
    """Paths of a photographed texture set (``diff``, ``arm``, ``nor_gl``), or None."""
    return _files("textures", name)


def model(name: str) -> dict[str, Path] | None:
    """Paths of a downloaded CC0 model (``gltf`` plus its buffers and textures), or None."""
    return _files("models", name)


def sky(name: str) -> dict[str, Path] | None:
    return _files("skies", name)


def credits() -> list[dict[str, str]]:
    """Every pinned asset with its authors, for the manifest and NOTICE."""
    out = []
    for kind in ("textures", "models", "skies"):
        for name, item in sorted(lock().get(kind, {}).items()):
            out.append({"kind": kind, "name": name, "authors": item.get("authors", ""), "page": item.get("page", "")})
    return out
