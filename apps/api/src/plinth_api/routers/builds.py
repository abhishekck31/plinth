from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response, status

from ..deps import DB, Cfg, Ctx, CurrentCtx
from ..models import Build
from ..schemas import BuildOut
from ..services import build_out, serve_artifact
from ..storage import get_storage

router = APIRouter(prefix="/api/builds", tags=["builds"])

IMMUTABLE = "private, max-age=31536000, immutable"  # a build's artifacts never change


def _load(db: DB, ctx: Ctx, build_id: str) -> Build:
    b = db.get(Build, build_id)
    if b is None or b.project.workspace_id != ctx.workspace.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Build not found.")
    return b


@router.get("/{build_id}", response_model=BuildOut)
def get_build(build_id: str, ctx: CurrentCtx, db: DB) -> BuildOut:
    return build_out(_load(db, ctx, build_id))


@router.get("/{build_id}/model.glb")
def build_model(build_id: str, ctx: CurrentCtx, db: DB, s: Cfg) -> Response:
    return serve_artifact(get_storage(), _load(db, ctx, build_id).glb_key, "model/gltf-binary", s, IMMUTABLE)


@router.get("/{build_id}/manifest.json")
def build_manifest(build_id: str, ctx: CurrentCtx, db: DB, s: Cfg) -> Response:
    return serve_artifact(get_storage(), _load(db, ctx, build_id).manifest_key, "application/json", s, IMMUTABLE)
