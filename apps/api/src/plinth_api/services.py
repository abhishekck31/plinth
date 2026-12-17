"""Shared logic for routers: serialising, plan saving, limits, artifacts."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from fastapi.responses import RedirectResponse, Response, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from plinth_planspec import Plan, RateCard, estimate, summarize, validate_data

from .billing import tier_for
from .config import Settings
from .models import Build, PlanVersion, Project, Workspace
from .schemas import BuildOut, IssueOut, ProjectOut, VersionOut
from .storage import Storage


def plan_hash(plan: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def latest_version(db: Session, project: Project) -> PlanVersion | None:
    return db.scalar(
        select(PlanVersion).where(PlanVersion.project_id == project.id).order_by(PlanVersion.number.desc()).limit(1)
    )


def latest_build(db: Session, project: Project, succeeded: bool = False) -> Build | None:
    q = select(Build).where(Build.project_id == project.id)
    if succeeded:
        q = q.where(Build.status == "succeeded")
    return db.scalar(q.order_by(Build.created_at.desc()).limit(1))


def save_plan(
    db: Session, project: Project, data: dict[str, Any], message: str | None, user_id: str | None, s: Settings
) -> PlanVersion:
    """Validate and store a new version. Schema errors are refused; plan-level errors are stored and flagged."""
    if len(json.dumps(data)) > s.max_plan_bytes:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "The plan is too large.")
    plan, report = validate_data(data)
    if plan is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"message": "The plan does not match the format.", "issues": report.to_dict()["issues"]},
        )
    clean = plan.model_dump(mode="json", exclude_none=True)
    h = plan_hash(clean)
    prev = latest_version(db, project)
    if prev is not None and prev.plan_hash == h:
        return prev
    v = PlanVersion(
        project_id=project.id,
        number=(prev.number + 1) if prev else 1,
        plan=clean,
        plan_hash=h,
        message=message,
        issues=report.to_dict()["issues"],
        valid=report.ok,
        created_by=user_id,
    )
    db.add(v)
    project.updated_at = datetime.now(UTC)
    db.commit()
    return v


def version_out(v: PlanVersion) -> VersionOut:
    return VersionOut(
        number=v.number,
        message=v.message,
        valid=v.valid,
        created_at=v.created_at,
        issues=[IssueOut(**i) for i in v.issues or []],
    )


def build_out(b: Build) -> BuildOut:
    done = b.status == "succeeded"
    return BuildOut(
        id=b.id,
        project_id=b.project_id,
        version_number=b.version.number,
        status=b.status,  # type: ignore[arg-type,unused-ignore]
        progress=b.progress,
        stage=b.stage,
        error=b.error,
        options=b.options or {},
        created_at=b.created_at,
        started_at=b.started_at,
        finished_at=b.finished_at,
        stats=(b.manifest or {}).get("stats") if done else None,
        model_url=f"/api/builds/{b.id}/model.glb" if done else None,
        manifest_url=f"/api/builds/{b.id}/manifest.json" if done else None,
    )


def project_out(db: Session, p: Project, s: Settings, with_summary: bool = False) -> ProjectOut:
    v = latest_version(db, p)
    b = latest_build(db, p)
    summary = None
    if with_summary and v is not None:
        try:
            summary = summarize(Plan.model_validate(v.plan))
        except Exception:
            summary = None
    return ProjectOut(
        id=p.id,
        name=p.name,
        client_name=p.client_name,
        address=p.address,
        notes=p.notes,
        archived=p.archived,
        share_enabled=p.share_enabled,
        share_quote=p.share_quote,
        share_url=share_url(p, s) if p.share_enabled else None,
        has_underlay=bool(p.underlay_key),
        created_at=p.created_at,
        updated_at=p.updated_at,
        latest_version=v.number if v else None,
        latest_build=build_out(b) if b else None,
        summary=summary,
    )


def share_url(p: Project, s: Settings) -> str:
    return f"{s.public_url.rstrip('/')}/s/{p.share_token}"


def month_start() -> datetime:
    now = datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def usage(db: Session, ws: Workspace) -> dict[str, int]:
    projects = (
        db.scalar(
            select(func.count()).select_from(Project).where(Project.workspace_id == ws.id, Project.archived.is_(False))
        )
        or 0
    )
    builds = (
        db.scalar(
            select(func.count())
            .select_from(Build)
            .join(Project, Project.id == Build.project_id)
            .where(Project.workspace_id == ws.id, Build.created_at >= month_start())
        )
        or 0
    )
    return {"projects": int(projects), "builds_this_month": int(builds)}


def check_limit(db: Session, ws: Workspace, s: Settings, what: str) -> None:
    tier = tier_for(ws.tier, s)
    u = usage(db, ws)
    if what == "project" and tier.projects is not None and u["projects"] >= tier.projects:
        raise HTTPException(
            status.HTTP_402_PAYMENT_REQUIRED, f"The {tier.name} plan allows {tier.projects} active projects."
        )
    if what == "build" and tier.builds_per_month is not None and u["builds_this_month"] >= tier.builds_per_month:
        raise HTTPException(
            status.HTTP_402_PAYMENT_REQUIRED, f"The {tier.name} plan allows {tier.builds_per_month} builds a month."
        )


def serve_artifact(st: Storage, key: str | None, media_type: str, s: Settings, cache: str) -> Response:
    if not key or st.size(key) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not built yet.")
    if s.artifact_redirect:
        url = st.presigned_url(key)
        if url:
            return RedirectResponse(url, status_code=status.HTTP_302_FOUND)
    headers = {"Cache-Control": cache, "X-Content-Type-Options": "nosniff"}
    size = st.size(key)
    if size is not None:
        headers["Content-Length"] = str(size)
    return StreamingResponse(st.stream(key), media_type=media_type, headers=headers)


def rate_card(ws: Workspace | None) -> RateCard:
    """The workspace's own rates, or the defaults when it has not set any."""
    if ws is not None and ws.rates:
        try:
            return RateCard.model_validate(ws.rates)
        except ValueError:
            pass
    return RateCard()


def project_estimate(db: Session, p: Project) -> dict[str, Any] | None:
    v = latest_version(db, p)
    if v is None or not v.valid:
        return None
    return estimate(Plan.model_validate(v.plan), rate_card(db.get(Workspace, p.workspace_id)))
