from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from plinth_planspec import RateCard

HexColor = str


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ------------------------------------------------------------------ auth
class SignupIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=10, max_length=256)
    workspace: str | None = Field(default=None, max_length=120)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=256)


class UserOut(Out):
    id: str
    email: str
    name: str


class WorkspaceOut(Out):
    id: str
    name: str
    tier: str
    brand_name: str | None
    brand_color: str | None
    brand_contact: str | None
    rates: dict[str, Any] | None = None


class WorkspacePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    brand_name: str | None = Field(default=None, max_length=120)
    brand_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    brand_contact: str | None = Field(default=None, max_length=200)
    rates: RateCard | None = Field(default=None, description="The workspace's rate card for estimates.")


class MeOut(BaseModel):
    user: UserOut
    workspace: WorkspaceOut


class TokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class TokenOut(Out):
    id: str
    name: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None


class TokenCreated(TokenOut):
    token: str = Field(description="Shown once. Send as 'Authorization: Bearer <token>'.")


# --------------------------------------------------------------- projects
class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    client_name: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=240)
    notes: str | None = Field(default=None, max_length=5000)
    plan: dict[str, Any] | None = Field(default=None, description="Optional first plan version.")


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    client_name: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=240)
    notes: str | None = Field(default=None, max_length=5000)
    archived: bool | None = None
    share_quote: bool | None = Field(default=None, description="Show the estimate on the share link.")


class BuildOut(Out):
    id: str
    project_id: str
    version_number: int
    status: Literal["queued", "running", "succeeded", "failed"]
    progress: float
    stage: str | None
    error: str | None
    options: dict[str, Any]
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    stats: dict[str, Any] | None = None
    model_url: str | None = None
    manifest_url: str | None = None


class ProjectOut(Out):
    id: str
    name: str
    client_name: str | None
    address: str | None
    notes: str | None
    archived: bool
    share_enabled: bool
    share_quote: bool = False
    share_url: str | None
    has_underlay: bool
    created_at: datetime
    updated_at: datetime
    latest_version: int | None
    latest_build: BuildOut | None
    summary: dict[str, Any] | None = None


class IssueOut(BaseModel):
    severity: Literal["error", "warning"]
    code: str
    message: str
    path: str
    element_id: str | None = None


class ReportOut(BaseModel):
    ok: bool
    issues: list[IssueOut]


class PlanSaveIn(BaseModel):
    plan: dict[str, Any]
    message: str | None = Field(default=None, max_length=200)


class VersionOut(BaseModel):
    number: int
    message: str | None
    valid: bool
    created_at: datetime
    issues: list[IssueOut]


class PlanOut(BaseModel):
    version: VersionOut
    plan: dict[str, Any]


class BuildIn(BaseModel):
    version: int | None = Field(default=None, description="Plan version to build; the newest by default.")
    furniture: bool = True
    preset: Literal["warm-modern", "minimal", "earthy", "monochrome"] | None = None
    texture_size: Literal[256, 512, 1024] = 512
    lighting: Literal["baked", "live"] = Field(
        default="baked", description="Bake soft, shadowed light into the model (about a minute), or light it live."
    )
    quality: Literal["draft", "standard", "high"] = "standard"


class EstimateIn(BaseModel):
    plan: dict[str, Any]
    rates: RateCard | None = None


class ShareOut(BaseModel):
    enabled: bool
    url: str | None
    token: str


class PublicShareOut(BaseModel):
    project: str
    client_name: str | None
    brand: dict[str, str | None]
    model_url: str | None
    manifest: dict[str, Any] | None
    built_at: datetime | None
    quote: dict[str, Any] | None = None


class BillingOut(BaseModel):
    provider: str
    tier: str
    tier_name: str
    limits: dict[str, Any]
    usage: dict[str, int]


class CheckoutIn(BaseModel):
    tier: Literal["studio"] = "studio"
