from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request, status

from ..billing import BillingError, get_billing, tier_for
from ..deps import DB, Cfg, CurrentCtx
from ..models import Workspace
from ..schemas import BillingOut, CheckoutIn
from ..services import usage

router = APIRouter(prefix="/api/billing", tags=["billing"])


@router.get("", response_model=BillingOut)
def billing(ctx: CurrentCtx, db: DB, s: Cfg) -> BillingOut:
    t = tier_for(ctx.workspace.tier, s)
    return BillingOut(
        provider=s.billing_provider,
        tier=t.id,
        tier_name=t.name,
        limits={"projects": t.projects, "builds_per_month": t.builds_per_month, "branding": t.branding},
        usage=usage(db, ctx.workspace),
    )


@router.post("/checkout")
def checkout(body: CheckoutIn, ctx: CurrentCtx, s: Cfg) -> dict[str, Any]:
    if ctx.role != "owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the workspace owner can change the plan.")
    try:
        return get_billing(s).checkout(ctx.workspace.id, body.tier, ctx.user.email)
    except BillingError as exc:
        raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, str(exc)) from exc


@router.post("/webhook/{provider}", include_in_schema=False)
async def webhook(provider: str, request: Request, db: DB, s: Cfg) -> dict[str, bool]:
    if provider != s.billing_provider:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    body = await request.body()
    try:
        change = get_billing(s).parse_webhook(body, {k.lower(): v for k, v in request.headers.items()})
    except BillingError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid webhook.") from exc
    if change:
        ws_id, tier, sub_id = change
        ws = db.get(Workspace, ws_id)
        if ws is not None:
            ws.tier, ws.billing_subscription_id = tier, sub_id
            db.commit()
    return {"ok": True}
