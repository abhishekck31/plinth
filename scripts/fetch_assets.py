#!/usr/bin/env python3
"""Download the photographed CC0 assets listed in ``assets/assets.lock.json``.

Every file is pinned to a mirror commit and checked against its SHA-256, so a
build sees exactly the same pixels every time. Files land in ``assets/cache``
(or ``$PLINTH_ASSETS_DIR``); files already there with the right hash are kept.

The builder works without these files and falls back to its procedural
textures, so tests stay offline; run this script for photoreal output.

Usage: python3 scripts/fetch_assets.py [--dest DIR] [--only NAME ...]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "assets" / "assets.lock.json"


# what every fetched file ends up as: readable by any user, like a file from the package manager
READABLE = 0o644


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(url: str, dest: Path, sha: str, tries: int = 4) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(tries):
        fd, tmp = tempfile.mkstemp(dir=dest.parent, suffix=".part")
        os.close(fd)
        try:
            with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as out:
                while chunk := r.read(1 << 20):
                    out.write(chunk)
            got = _sha256(Path(tmp))
            if got != sha:
                raise ValueError(f"hash mismatch for {url}: {got}")
            # mkstemp makes the file owner-only; the builder may run as another user
            os.chmod(tmp, READABLE)
            os.replace(tmp, dest)
            return
        except Exception as e:  # network blips: retry, then give up loudly
            Path(tmp).unlink(missing_ok=True)
            if attempt == tries - 1:
                raise RuntimeError(f"could not fetch {url}: {e}") from e
            time.sleep(2 * (attempt + 1))


def entries(lock: dict) -> list[tuple[str, str, str, str]]:
    """(kind/name, local file name, url, sha256) for every pinned file."""
    out = []
    for kind in ("textures", "models", "skies"):
        for name, item in sorted(lock.get(kind, {}).items()):
            for key, f in sorted(item["files"].items()):
                local = f.get("path") or f"{key}{Path(f['url']).suffix}"
                out.append((f"{kind}/{name}", local, f["url"], f["sha256"]))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dest", type=Path, default=Path(os.environ.get("PLINTH_ASSETS_DIR", ROOT / "assets" / "cache")))
    ap.add_argument("--only", nargs="*", help="asset names to fetch (default: all)")
    args = ap.parse_args(argv)
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    todo = [e for e in entries(lock) if not args.only or e[0].split("/", 1)[1] in args.only]
    fetched = kept = 0
    for group, local, url, sha in todo:
        dest = args.dest / group / local
        if dest.is_file() and _sha256(dest) == sha:
            os.chmod(dest, READABLE)
            kept += 1
            continue
        _download(url, dest, sha)
        fetched += 1
    print(f"assets: {fetched} fetched, {kept} already present, in {args.dest}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
