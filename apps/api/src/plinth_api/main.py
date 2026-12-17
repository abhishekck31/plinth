from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text

from . import __version__
from .config import Settings, get_settings
from .db import engine, init_engine
from .jobqueue import get_queue
from .routers import auth, billing, builds, meta, projects, public
from .storage import get_storage

log = logging.getLogger("plinth")


def create_app(settings: Settings | None = None) -> FastAPI:
    s = settings or get_settings()
    init_engine(s.database_url)
    app = FastAPI(
        title="Plinth API",
        version=__version__,
        description="Floor plans in, interactive 3D models and share links out.",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.dependency_overrides[get_settings] = lambda: s

    if s.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=s.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["authorization", "content-type", "x-plinth-csrf"],
        )

    @app.middleware("http")
    async def security_headers(request: Request, call_next: Any) -> Any:
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.url.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    for r in (auth.router, projects.router, builds.router, public.router, meta.router, billing.router):
        app.include_router(r)

    @app.get("/api/healthz", tags=["ops"])
    def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/readyz", tags=["ops"])
    def readyz() -> JSONResponse:
        checks = {"database": False, "storage": False, "queue": False}
        try:
            with engine().connect() as c:
                c.execute(text("select 1"))
            checks["database"] = True
        except Exception:
            log.exception("database not ready")
        checks["storage"] = get_storage().ping()
        checks["queue"] = get_queue().ping()
        ok = all(checks.values())
        return JSONResponse({"ready": ok, "checks": checks}, status_code=200 if ok else 503)

    web_dir = _web_dir()
    web = Path(web_dir) if web_dir else None
    if web is not None and (web / "index.html").is_file():
        # Single-box installs can let the API serve the built web app too.
        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            f = (web / path).resolve()
            if path and f.is_file() and web.resolve() in f.parents:
                return FileResponse(f)
            return FileResponse(web / "index.html")

    return app


def _web_dir() -> str | None:
    import os

    return os.environ.get("PLINTH_WEB_DIR")


_app: FastAPI | None = None


def __getattr__(name: str) -> Any:  # lazy ``uvicorn plinth_api.main:app``
    global _app
    if name == "app":
        if _app is None:
            _app = create_app()
        return _app
    raise AttributeError(name)
