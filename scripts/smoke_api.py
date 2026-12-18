"""End-to-end smoke test of a running Plinth: walks the API calls the web app makes.

Usage: python scripts/smoke_api.py http://localhost:8080 examples/plans/demo-duplex.json

Signs up a throwaway studio, saves the plan, builds it, fetches the model, turns on the share link,
reads the public share page without a cookie, then deletes the project. Exits 1 on the first failure.
"""

from __future__ import annotations

import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

OK = (200, 201, 202, 204)


class Client:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method: str, path: str, body: Any = None, raw: bool = False) -> tuple[int, Any]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("X-Plinth-CSRF", "1")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with self.opener.open(req) as r:
                payload = r.read()
                return r.status, payload if raw else (json.loads(payload) if payload else None)
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()[:300]


def check(label: str, status: int, detail: Any = "") -> None:
    good = status in OK
    print(f"{'ok ' if good else 'BAD'} {status} {label} {detail if not good else ''}".rstrip())
    if not good:
        sys.exit(1)


def main(base: str, plan_path: str) -> None:
    c = Client(base)
    email = f"smoke-{uuid.uuid4().hex[:8]}@example.com"
    signup = {"name": "Smoke", "workspace": "Smoke Studio", "email": email, "password": "correct-horse-1"}
    st, body = c.call("POST", "/api/auth/signup", signup)
    check("sign up", st, body)
    st, body = c.call("GET", "/api/me")
    check("me", st, body)

    st, project = c.call("POST", "/api/projects", {"name": "Smoke duplex"})
    check("create project", st, project)
    pid = project["id"]
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    st, body = c.call("PUT", f"/api/projects/{pid}/plan", {"plan": plan, "message": "smoke"})
    check("save plan", st, body)

    st, body = c.call("POST", f"/api/projects/{pid}/builds", {})
    check("start build", st, body)
    builds: list[dict[str, Any]] = []
    # a standard-quality bake with the photographed kit takes a few minutes on a CI runner;
    # the API itself allows 15 (build_timeout_s)
    for _ in range(600):
        st, builds = c.call("GET", f"/api/projects/{pid}/builds")
        if builds and builds[0]["status"] in ("succeeded", "failed"):
            break
        time.sleep(1)
    latest = builds[0]
    print(f"    build {latest['status']}: {latest.get('stats') or latest.get('error')}")
    if latest["status"] != "succeeded":
        sys.exit(1)

    model_url = latest["model_url"]
    path = model_url[len(c.base) :] if model_url.startswith(c.base) else model_url
    st, glb = c.call("GET", path, raw=True)
    check(f"fetch model ({len(glb)} bytes)", st, glb)
    if glb[:4] != b"glTF":
        print("BAD model is not a glb")
        sys.exit(1)

    st, share = c.call("POST", f"/api/projects/{pid}/share?enabled=true&rotate=false")
    check("turn on share link", st, share)
    with urllib.request.urlopen(f"{c.base}/api/share/{share['token']}") as r:  # no cookie
        public = json.loads(r.read())
    levels = [level["id"] for level in public["manifest"]["levels"]]
    print(f"ok  200 public share page: {public['project']!r}, levels {levels}")

    st, body = c.call("GET", "/api/billing")
    check("billing", st, body)
    st, token = c.call("POST", "/api/tokens", {"name": "smoke"})
    check("create API token", st, token)
    st, body = c.call("DELETE", f"/api/tokens/{token['id']}")
    check("revoke API token", st, body)
    st, body = c.call("DELETE", f"/api/projects/{pid}")
    check("delete project", st, body)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
