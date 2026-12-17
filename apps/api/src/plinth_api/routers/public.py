"""The public share page's API. No sign-in; the unguessable token is the key."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from ..billing import tier_for
from ..deps import DB, Cfg
from ..models import Project, Workspace
from ..schemas import PublicShareOut
from ..services import latest_build, project_estimate, serve_artifact
from ..storage import get_storage

router = APIRouter(prefix="/api/share", tags=["share"])


def _project(db: DB, token: str) -> Project:
    p = db.scalar(select(Project).where(Project.share_token == token))
    if p is None or not p.share_enabled or p.archived:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link is not active.")
    return p


@router.get("/{token}", response_model=PublicShareOut)
def share(token: str, db: DB, s: Cfg, response: Response) -> PublicShareOut:
    p = _project(db, token)
    b = latest_build(db, p, succeeded=True)
    ws = db.get(Workspace, p.workspace_id)
    branded = ws is not None and tier_for(ws.tier, s).branding
    response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Robots-Tag"] = "noindex"
    manifest = None
    if b and b.manifest:
        # the public page gets what the viewer needs, not build internals
        manifest = {
            k: b.manifest.get(k) for k in ("name", "units", "display_units", "levels", "rooms", "bounds", "spawn")
        }
    return PublicShareOut(
        project=p.name,
        client_name=p.client_name,
        brand={
            "name": (ws.brand_name or ws.name) if ws and branded else None,
            "color": ws.brand_color if ws and branded else None,
            "contact": ws.brand_contact if ws and branded else None,
        },
        model_url=f"/api/share/{token}/model.glb?b={b.id}" if b else None,
        manifest=manifest,
        built_at=b.finished_at if b else None,
        quote=_public_quote(db, p) if p.share_quote else None,
    )


def _public_quote(db: DB, p: Project) -> dict[str, object] | None:
    est = project_estimate(db, p)
    if est is None:
        return None
    # clients see the lines and totals, not the firm's whole rate card
    return {k: v for k, v in est.items() if k != "rates"}


@router.get("/{token}/model.glb")
def share_model(token: str, db: DB, s: Cfg) -> Response:
    p = _project(db, token)
    b = latest_build(db, p, succeeded=True)
    resp = serve_artifact(get_storage(), b.glb_key if b else None, "model/gltf-binary", s, "public, max-age=300")
    resp.headers["X-Robots-Tag"] = "noindex"
    return resp
