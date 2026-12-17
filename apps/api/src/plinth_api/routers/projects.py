from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import select

from plinth_planspec import Plan, estimate_csv, render_svg

from ..deps import DB, Cfg, CurrentCtx, EditorCtx, load_project
from ..jobqueue import get_queue
from ..models import Build, PlanVersion, Project, share_token
from ..schemas import BuildIn, BuildOut, PlanOut, PlanSaveIn, ProjectIn, ProjectOut, ProjectPatch, ShareOut, VersionOut
from ..services import (
    build_out,
    check_limit,
    latest_version,
    project_estimate,
    project_out,
    save_plan,
    serve_artifact,
    share_url,
    version_out,
)
from ..storage import get_storage

router = APIRouter(prefix="/api/projects", tags=["projects"])

UNDERLAY_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}
MAGIC = {b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg", b"RIFF": "image/webp"}


@router.get("", response_model=list[ProjectOut])
def list_projects(ctx: CurrentCtx, db: DB, s: Cfg, archived: bool = False) -> list[ProjectOut]:
    q = (
        select(Project)
        .where(Project.workspace_id == ctx.workspace.id, Project.archived.is_(archived))
        .order_by(Project.updated_at.desc())
    )
    return [project_out(db, p, s) for p in db.scalars(q)]


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectIn, ctx: EditorCtx, db: DB, s: Cfg) -> ProjectOut:
    check_limit(db, ctx.workspace, s, "project")
    p = Project(
        workspace_id=ctx.workspace.id,
        name=body.name,
        client_name=body.client_name,
        address=body.address,
        notes=body.notes,
    )
    db.add(p)
    db.commit()
    if body.plan is not None:
        save_plan(db, p, body.plan, "First version", ctx.user.id, s)
    return project_out(db, p, s, with_summary=True)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: str, ctx: CurrentCtx, db: DB, s: Cfg) -> ProjectOut:
    return project_out(db, load_project(db, ctx, project_id), s, with_summary=True)


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(project_id: str, body: ProjectPatch, ctx: EditorCtx, db: DB, s: Cfg) -> ProjectOut:
    p = load_project(db, ctx, project_id)
    data = body.model_dump(exclude_unset=True)
    if data.get("archived") is False and p.archived:
        check_limit(db, ctx.workspace, s, "project")
    for k, v in data.items():
        setattr(p, k, v)
    db.commit()
    return project_out(db, p, s, with_summary=True)


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: str, ctx: EditorCtx, db: DB) -> Response:
    p = load_project(db, ctx, project_id)
    get_storage().delete_prefix(f"projects/{p.id}/")
    db.delete(p)
    db.commit()
    return Response(status_code=204)


# ------------------------------------------------------------------- plan
@router.get("/{project_id}/plan", response_model=PlanOut)
def get_plan(project_id: str, ctx: CurrentCtx, db: DB, version: int | None = None) -> PlanOut:
    p = load_project(db, ctx, project_id)
    if version is None:
        v = latest_version(db, p)
    else:
        v = db.scalar(select(PlanVersion).where(PlanVersion.project_id == p.id, PlanVersion.number == version))
    if v is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This project has no plan yet.")
    return PlanOut(version=version_out(v), plan=v.plan)


@router.put("/{project_id}/plan", response_model=PlanOut)
def put_plan(project_id: str, body: PlanSaveIn, ctx: EditorCtx, db: DB, s: Cfg) -> PlanOut:
    p = load_project(db, ctx, project_id)
    v = save_plan(db, p, body.plan, body.message, ctx.user.id, s)
    return PlanOut(version=version_out(v), plan=v.plan)


@router.get("/{project_id}/versions", response_model=list[VersionOut])
def list_versions(project_id: str, ctx: CurrentCtx, db: DB) -> list[VersionOut]:
    p = load_project(db, ctx, project_id)
    q = select(PlanVersion).where(PlanVersion.project_id == p.id).order_by(PlanVersion.number.desc()).limit(200)
    return [version_out(v) for v in db.scalars(q)]


@router.get("/{project_id}/plan.svg")
def plan_svg(
    project_id: str, ctx: CurrentCtx, db: DB, level: str | None = None, width: int = Query(640, ge=100, le=4000)
) -> Response:
    p = load_project(db, ctx, project_id)
    v = latest_version(db, p)
    if v is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This project has no plan yet.")
    plan = Plan.model_validate(v.plan)
    try:
        svg = render_svg(plan, level, width=width)
    except KeyError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such level.") from exc
    return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "private, max-age=60"})


@router.get("/{project_id}/estimate")
def get_estimate(
    project_id: str, ctx: CurrentCtx, db: DB, fmt: str = Query("json", alias="format", pattern="^(json|csv)$")
) -> Any:
    """The latest plan's quantities, priced with the workspace's rate card."""
    p = load_project(db, ctx, project_id)
    est = project_estimate(db, p)
    if est is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Save a valid plan first.")
    if fmt == "csv":
        name = "".join(c if c.isalnum() else "-" for c in p.name).strip("-").lower() or "estimate"
        return Response(
            estimate_csv(est),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{name}-estimate.csv"'},
        )
    return est


# ----------------------------------------------------------------- builds
@router.post("/{project_id}/builds", response_model=BuildOut, status_code=202)
def start_build(project_id: str, body: BuildIn, ctx: EditorCtx, db: DB, s: Cfg) -> BuildOut:
    p = load_project(db, ctx, project_id)
    if body.version is None:
        v = latest_version(db, p)
    else:
        v = db.scalar(select(PlanVersion).where(PlanVersion.project_id == p.id, PlanVersion.number == body.version))
    if v is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Save a plan before building.")
    if not v.valid:
        raise HTTPException(status.HTTP_409_CONFLICT, "Fix the errors in this plan version before building.")
    active = db.scalar(select(Build).where(Build.project_id == p.id, Build.status.in_(("queued", "running"))).limit(1))
    if active is not None:
        return build_out(active)
    check_limit(db, ctx.workspace, s, "build")
    b = Build(project_id=p.id, version_id=v.id, options=body.model_dump(exclude={"version"}, exclude_none=True))
    db.add(b)
    db.commit()
    get_queue().enqueue_build(b.id)
    db.refresh(b)
    return build_out(b)


@router.get("/{project_id}/builds", response_model=list[BuildOut])
def list_builds(project_id: str, ctx: CurrentCtx, db: DB) -> list[BuildOut]:
    p = load_project(db, ctx, project_id)
    q = select(Build).where(Build.project_id == p.id).order_by(Build.created_at.desc()).limit(50)
    return [build_out(b) for b in db.scalars(q)]


# ------------------------------------------------------------------ share
@router.get("/{project_id}/share", response_model=ShareOut)
def get_share(project_id: str, ctx: CurrentCtx, db: DB, s: Cfg) -> ShareOut:
    p = load_project(db, ctx, project_id)
    return ShareOut(enabled=p.share_enabled, url=share_url(p, s) if p.share_enabled else None, token=p.share_token)


@router.post("/{project_id}/share", response_model=ShareOut)
def set_share(project_id: str, ctx: EditorCtx, db: DB, s: Cfg, enabled: bool = True, rotate: bool = False) -> ShareOut:
    """Turn the public link on or off. ``rotate`` makes a new link and retires the old one."""
    p = load_project(db, ctx, project_id)
    p.share_enabled = enabled
    if rotate:
        p.share_token = share_token()
    db.commit()
    return ShareOut(enabled=p.share_enabled, url=share_url(p, s) if p.share_enabled else None, token=p.share_token)


# ---------------------------------------------------------------- underlay
@router.put("/{project_id}/underlay", status_code=204)
async def put_underlay(project_id: str, file: UploadFile, ctx: EditorCtx, db: DB, s: Cfg) -> Response:
    """Upload a scan or photo of the paper plan to trace over in the editor."""
    p = load_project(db, ctx, project_id)
    data = await file.read(s.max_underlay_bytes + 1)
    if len(data) > s.max_underlay_bytes:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "The image is too large.")
    kind = next((t for m, t in MAGIC.items() if data.startswith(m)), None)
    if kind is None or (kind == "image/webp" and data[8:12] != b"WEBP"):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Upload a PNG, JPEG or WebP image.")
    key = f"projects/{p.id}/underlay.{UNDERLAY_TYPES[kind]}"
    st = get_storage()
    if p.underlay_key and p.underlay_key != key:
        st.delete_prefix(p.underlay_key)
    st.put(key, data, kind)
    p.underlay_key = key
    db.commit()
    return Response(status_code=204)


@router.get("/{project_id}/underlay")
def get_underlay(project_id: str, ctx: CurrentCtx, db: DB, s: Cfg) -> Response:
    p = load_project(db, ctx, project_id)
    ext = (p.underlay_key or "").rsplit(".", 1)[-1]
    media = {v: k for k, v in UNDERLAY_TYPES.items()}.get(ext, "application/octet-stream")
    return serve_artifact(get_storage(), p.underlay_key, media, s, "private, max-age=300")


@router.delete("/{project_id}/underlay", status_code=204)
def delete_underlay(project_id: str, ctx: EditorCtx, db: DB) -> Response:
    p = load_project(db, ctx, project_id)
    if p.underlay_key:
        get_storage().delete_prefix(p.underlay_key)
        p.underlay_key = None
        db.commit()
    return Response(status_code=204)
