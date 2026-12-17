from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings, get_settings
from .db import get_db, utcnow
from .models import ApiToken, Membership, Project, User, Workspace
from .security import TOKEN_PREFIX, hash_token, read_session

SESSION_COOKIE = "plinth_session"
CSRF_HEADER = "x-plinth-csrf"
SAFE = {"GET", "HEAD", "OPTIONS"}

DB = Annotated[Session, Depends(get_db)]
Cfg = Annotated[Settings, Depends(get_settings)]


@dataclass
class Ctx:
    user: User
    workspace: Workspace
    role: str


def _user(request: Request, db: Session, s: Settings) -> User | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        raw = auth[7:].strip()
        if not raw.startswith(TOKEN_PREFIX):
            return None
        tok = db.scalar(select(ApiToken).where(ApiToken.token_hash == hash_token(raw), ApiToken.revoked.is_(False)))
        if tok is None:
            return None
        tok.last_used_at = utcnow()
        db.commit()
        return db.get(User, tok.user_id)
    cookie = request.cookies.get(SESSION_COOKIE)
    if not cookie:
        return None
    uid = read_session(cookie, s.secret_key)
    if uid is None:
        return None
    # Cookie-authenticated writes must carry a custom header. Browsers cannot add one
    # cross-site without a CORS preflight, which this API does not grant to other origins.
    if request.method not in SAFE and request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing CSRF header.")
    return db.get(User, uid)


def current(request: Request, db: DB, s: Cfg) -> Ctx:
    user = _user(request, db, s)
    if user is None or not user.is_active:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Sign in to continue.", headers={"WWW-Authenticate": "Bearer"}
        )
    m = db.scalar(select(Membership).where(Membership.user_id == user.id).order_by(Membership.id))
    if m is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not a member of any workspace.")
    return Ctx(user, m.workspace, m.role)


CurrentCtx = Annotated[Ctx, Depends(current)]


def editor(ctx: CurrentCtx) -> Ctx:
    if ctx.role == "viewer":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role can only view projects.")
    return ctx


EditorCtx = Annotated[Ctx, Depends(editor)]


def load_project(db: Session, ctx: Ctx, project_id: str) -> Project:
    p = db.get(Project, project_id)
    if p is None or p.workspace_id != ctx.workspace.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    return p
