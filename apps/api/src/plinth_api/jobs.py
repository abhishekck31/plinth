"""The build job: plan version -> builder subprocess -> artifacts in storage.

The builder runs as a separate process (``PLINTH_BUILDER_CMD``) so a crash or
memory leak inside Blender can never take down the worker, and a hard timeout
always applies.
"""

from __future__ import annotations

import json
import logging
import re
import shlex
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .config import get_settings
from .db import session, utcnow
from .models import Build
from .storage import get_storage

log = logging.getLogger("plinth.jobs")
PROGRESS = re.compile(r"^\[\s*([\d.]+)%\]\s*(.*)$")


def artifact_prefix(build: Build) -> str:
    return f"projects/{build.project_id}/builds/{build.id}/"


def run_build(build_id: str) -> None:
    s = get_settings()
    db = session()
    try:
        build = db.get(Build, build_id)
        if build is None or build.status not in ("queued", "running"):
            return
        build.status, build.started_at, build.stage, build.progress = "running", utcnow(), "starting", 0.0
        db.commit()
        plan = build.version.plan
        opts = build.options or {}

        with tempfile.TemporaryDirectory(prefix="plinth-build-") as tmp:
            work = Path(tmp)
            plan_path = work / "plan.json"
            out = work / "out"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            cmd = [*shlex.split(s.builder_cmd), str(plan_path), "--out", str(out)]
            if opts.get("furniture") is False:
                cmd.append("--no-furniture")
            if opts.get("preset"):
                cmd += ["--preset", str(opts["preset"])]
            if opts.get("texture_size"):
                cmd += ["--texture-size", str(int(opts["texture_size"]))]
            if opts.get("lighting") in ("baked", "live"):
                cmd += ["--lighting", str(opts["lighting"])]
            if opts.get("quality") in ("draft", "standard", "high"):
                cmd += ["--quality", str(opts["quality"])]

            current = build

            def on_progress(frac: float, stage: str) -> None:
                current.progress, current.stage = round(frac, 3), stage[:80]
                db.commit()

            code, tail = _run(cmd, work, s.build_timeout_s, on_progress)
            glb, man = out / "model.glb", out / "manifest.json"
            if code != 0 or not glb.is_file() or not man.is_file():
                raise RuntimeError(_clean(tail) or f"builder exited with code {code}")

            prefix = artifact_prefix(build)
            st = get_storage()
            st.put_file(prefix + "model.glb", glb, "model/gltf-binary")
            st.put_file(prefix + "manifest.json", man, "application/json")
            build.glb_key, build.manifest_key = prefix + "model.glb", prefix + "manifest.json"
            build.manifest = json.loads(man.read_text(encoding="utf-8"))
            build.status, build.progress, build.stage = "succeeded", 1.0, "done"
            build.finished_at = utcnow()
            db.commit()
    except Exception as exc:  # report every failure on the build itself
        log.exception("build %s failed", build_id)
        db.rollback()
        build = db.get(Build, build_id)
        if build is not None:
            build.status, build.error, build.finished_at = "failed", str(exc)[:2000], utcnow()
            db.commit()
    finally:
        db.close()


def _run(cmd: list[str], cwd: Path, timeout: int, on_progress: Callable[[float, str], None]) -> tuple[int, list[str]]:
    """Run the builder, streaming its progress lines; kill it after ``timeout`` seconds."""
    killed = threading.Event()
    with (cwd / "stdout.log").open("wb") as stdout:
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=stdout, stderr=subprocess.PIPE, text=True, bufsize=1)

        def kill() -> None:
            killed.set()
            proc.kill()

        timer = threading.Timer(timeout, kill)
        timer.start()
        tail: list[str] = []
        last = 0.0
        try:
            assert proc.stderr is not None
            for raw in proc.stderr:
                line = raw.rstrip()
                if not line:
                    continue
                m = PROGRESS.match(line)
                if m:
                    now = time.monotonic()
                    if now - last > 0.5:
                        on_progress(float(m.group(1)) / 100, m.group(2))
                        last = now
                    continue
                tail = [*tail, line][-20:]
            code = proc.wait()
        finally:
            timer.cancel()
    if killed.is_set():
        tail.append(f"The build took longer than {timeout} s and was stopped.")
    return code, tail


def _clean(lines: list[str]) -> str:
    keep = [ln for ln in lines if not ln.startswith(("INFO", "Warning: "))]
    return "\n".join(keep[-8:])
