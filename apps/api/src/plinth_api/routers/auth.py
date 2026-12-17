from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import func, select

from ..deps import DB, SESSION_COOKIE, Cfg, CurrentCtx
from ..models import ApiToken, Membership, User, Workspace
from ..schemas import LoginIn, MeOut, SignupIn, TokenCreated, TokenIn, TokenOut, UserOut, WorkspaceOut, WorkspacePatch
from ..security import DUMMY_HASH, hash_password, make_session, new_api_token, verify_password

router = APIRouter(prefix="/api", tags=["auth"])

# A small in-process limiter on sign-in attempts per address and per client.
# Multi-instance deployments should also rate-limit at the proxy.
_ATTEMPTS: dict[str, deque[float]] = defaultdict(deque)
WINDOW, MAX_ATTEMPTS = 600.0, 10


def _throttle(key: str) -> None:
    q = _ATTEMPTS[key]
    now = time.monotonic()
    while q and now - q[0] > WINDOW:
        q.popleft()
    if len(q) >= MAX_ATTEMPTS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again in a few minutes.")
    q.append(now)


def _set_cookie(resp: Response, user: User, s: Cfg) -> None:
    resp.set_cookie(
        SESSION_COOKIE,
        make_session(user.id, s.secret_key, s.session_days),
        max_age=s.session_days * 86400,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
        path="/",
    )


def _me(user: User, ws: Workspace) -> MeOut:
    return MeOut(user=UserOut.model_validate(user), workspace=WorkspaceOut.model_validate(ws))


@router.post("/auth/signup", response_model=MeOut, status_code=201)
def signup(body: SignupIn, resp: Response, db: DB, s: Cfg) -> MeOut:
    if not s.signup_open:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sign-up is closed on this server.")
    email = body.email.lower()
    if db.scalar(select(func.count()).select_from(User).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this e-mail already exists.")
    user = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password))
    ws = Workspace(name=(body.workspace or f"{body.name.strip()}'s studio").strip())
    db.add_all([user, ws])
    db.flush()
    db.add(Membership(user_id=user.id, workspace_id=ws.id, role="owner"))
    db.commit()
    _set_cookie(resp, user, s)
    return _me(user, ws)


@router.post("/auth/login", response_model=MeOut)
def login(body: LoginIn, request: Request, resp: Response, db: DB, s: Cfg) -> MeOut:
    email = body.email.lower()
    _throttle(f"e:{email}")
    _throttle(f"ip:{request.client.host if request.client else '-'}")
    user = db.scalar(select(User).where(User.email == email))
    ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if user is None or not ok or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-mail or password is wrong.")
    _ATTEMPTS.pop(f"e:{email}", None)
    m = db.scalar(select(Membership).where(Membership.user_id == user.id).order_by(Membership.id))
    if m is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not a member of any workspace.")
    _set_cookie(resp, user, s)
    return _me(user, m.workspace)


@router.post("/auth/logout", status_code=204)
def logout(resp: Response) -> Response:
    resp.delete_cookie(SESSION_COOKIE, path="/")
    resp.status_code = 204
    return resp


@router.get("/me", response_model=MeOut)
def me(ctx: CurrentCtx) -> MeOut:
    return _me(ctx.user, ctx.workspace)


@router.patch("/workspace", response_model=WorkspaceOut)
def update_workspace(body: WorkspacePatch, ctx: CurrentCtx, db: DB) -> WorkspaceOut:
    if ctx.role != "owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the workspace owner can change it.")
    ws = ctx.workspace
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(ws, k, v)
    db.commit()
    return WorkspaceOut.model_validate(ws)


@router.get("/tokens", response_model=list[TokenOut], tags=["tokens"])
def list_tokens(ctx: CurrentCtx, db: DB) -> list[ApiToken]:
    return list(
        db.scalars(
            select(ApiToken)
            .where(ApiToken.user_id == ctx.user.id, ApiToken.revoked.is_(False))
            .order_by(ApiToken.created_at)
        )
    )


@router.post("/tokens", response_model=TokenCreated, status_code=201, tags=["tokens"])
def create_token(body: TokenIn, ctx: CurrentCtx, db: DB) -> TokenCreated:
    raw, prefix, digest = new_api_token()
    tok = ApiToken(user_id=ctx.user.id, name=body.name, prefix=prefix, token_hash=digest)
    db.add(tok)
    db.commit()
    return TokenCreated(
        id=tok.id, name=tok.name, prefix=prefix, created_at=tok.created_at, last_used_at=None, token=raw
    )


@router.delete("/tokens/{token_id}", status_code=204, tags=["tokens"])
def revoke_token(token_id: str, ctx: CurrentCtx, db: DB) -> Response:
    tok = db.get(ApiToken, token_id)
    if tok is None or tok.user_id != ctx.user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Token not found.")
    tok.revoked = True
    db.commit()
    return Response(status_code=204)
