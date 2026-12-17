"""Stateless helpers for editors and integrations: validate, preview, catalogue."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, File, Form, HTTPException, Query, Response, UploadFile, status

from plinth_planspec import Plan, RateCard, estimate, estimate_csv, json_schema, render_svg, summarize, validate_data
from plinth_planspec.models import FloorFinish, OpeningType, RoomType

from ..deps import Cfg, CurrentCtx
from ..schemas import EstimateIn, ReportOut

router = APIRouter(prefix="/api", tags=["plans"])


def _catalog() -> dict[str, list[float]]:
    from plinth_builder.furniture.catalog import DEFAULT_SIZE

    return {k: list(v) for k, v in sorted(DEFAULT_SIZE.items())}


@router.get("/meta")
def meta() -> dict[str, Any]:
    from plinth_builder.palette import preset_names

    return {
        "room_types": [t.value for t in RoomType],
        "floor_finishes": [f.value for f in FloorFinish],
        "opening_types": [o.value for o in OpeningType],
        "presets": ["warm-modern", *preset_names()],
        "furniture": _catalog(),
        "default_rates": RateCard().model_dump(),
    }


@router.get("/plan-schema")
def plan_schema() -> dict[str, Any]:
    return json_schema()


@router.post("/plans/validate", response_model=ReportOut)
def validate_plan(plan: dict[str, Any] = Body(...)) -> ReportOut:
    _, report = validate_data(plan)
    return ReportOut.model_validate(report.to_dict())


@router.post("/plans/summary")
def plan_summary(plan: dict[str, Any] = Body(...)) -> dict[str, Any]:
    p, report = validate_data(plan)
    if p is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, report.to_dict())
    return summarize(p)


@router.post("/plans/estimate")
def plan_estimate(body: EstimateIn, fmt: str = Query("json", alias="format", pattern="^(json|csv)$")) -> Any:
    """Quantities and a priced estimate for any plan, with the default or a given rate card."""
    p, report = validate_data(body.plan)
    if p is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, report.to_dict())
    est = estimate(p, body.rates)
    if fmt == "csv":
        return Response(estimate_csv(est), media_type="text/csv")
    return est


@router.post("/plans/preview.svg")
def preview(
    plan: dict[str, Any] = Body(...), level: str | None = None, width: int = Query(640, ge=100, le=4000)
) -> Response:
    p, report = validate_data(plan)
    if p is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, report.to_dict())
    assert isinstance(p, Plan)
    try:
        svg = render_svg(p, level, width=width)
    except KeyError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such level.") from exc
    return Response(svg, media_type="image/svg+xml")


def _drawing_kind(data: bytes) -> str | None:
    if data.startswith(b"%PDF-"):
        return ".pdf"
    head = data[:4096]
    if head.startswith(b"AutoCAD Binary DXF") or (b"SECTION" in head and (b"HEADER" in head or b"ENTITIES" in head)):
        return ".dxf"
    return None


@router.post("/plans/import")
def import_plan(
    ctx: CurrentCtx,
    s: Cfg,
    file: UploadFile = File(...),
    scale: float | None = Form(None, gt=0, le=10_000, description="PDF drawing scale, e.g. 100 for 1:100."),
    units: str | None = Form(None, pattern="^(mm|cm|m|in|ft)$", description="DXF units, if the file is wrong."),
    page: int = Form(1, ge=1, le=500),
) -> dict[str, Any]:
    """Read a CAD drawing (DXF) or a vector PDF into a plan, without saving it.

    The editor shows the result for checking and saves it as a new version. The
    reading is deterministic: the same file always gives the same plan.
    """
    from plinth_import import import_bytes
    from plinth_import.api import ImportError_

    data = file.file.read(s.max_import_bytes + 1)
    if len(data) > s.max_import_bytes:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "The drawing is too large.")
    kind = _drawing_kind(data)
    if kind is None:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "Upload a DXF or a PDF exported from CAD. For a scan or photo, trace it in the editor instead.",
        )
    try:
        plan = import_bytes(
            data, f"{file.filename or 'plan'}"[:80].rsplit(".", 1)[0] + kind, scale=scale, units=units, page=page - 1
        )
    except ImportError_ as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except Exception as exc:  # a malformed file must not take the server down
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Couldn't read this drawing.") from exc
    _, report = validate_data(plan)
    return {"plan": plan, "report": report.to_dict()}
