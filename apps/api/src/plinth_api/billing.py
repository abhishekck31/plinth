"""Plans, limits and a pluggable payment provider.

Plinth ships with billing switched off (``PLINTH_BILLING_PROVIDER=none``):
every workspace gets the limits of its ``tier`` and nobody is charged. The
Razorpay provider is a skeleton for the hosted version. It verifies webhook
signatures and maps subscription events to tiers, but creating a checkout
needs real keys and is not exercised by the tests.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Any, Protocol

from .config import Settings


@dataclass(frozen=True)
class Tier:
    id: str
    name: str
    projects: int | None  # None = unlimited
    builds_per_month: int | None
    branding: bool


TIERS: dict[str, Tier] = {
    "free": Tier("free", "Free", projects=3, builds_per_month=30, branding=False),
    "studio": Tier("studio", "Studio", projects=None, builds_per_month=2000, branding=True),
    "self_hosted": Tier("self_hosted", "Self-hosted", projects=None, builds_per_month=None, branding=True),
}


class BillingError(Exception):
    pass


class BillingProvider(Protocol):
    name: str

    def checkout(self, workspace_id: str, tier: str, email: str) -> dict[str, Any]: ...
    def parse_webhook(self, body: bytes, headers: dict[str, str]) -> tuple[str, str, str | None] | None: ...


class NoBilling:
    name = "none"

    def checkout(self, workspace_id: str, tier: str, email: str) -> dict[str, Any]:
        raise BillingError("Billing is not configured on this server.")

    def parse_webhook(self, body: bytes, headers: dict[str, str]) -> tuple[str, str, str | None] | None:
        raise BillingError("Billing is not configured on this server.")


class RazorpayBilling:
    """Razorpay Subscriptions. Event -> (workspace id, new tier, subscription id)."""

    name = "razorpay"
    API = "https://api.razorpay.com/v1"

    def __init__(self, s: Settings):
        if not (s.razorpay_key_id and s.razorpay_key_secret and s.razorpay_webhook_secret and s.razorpay_plan_pro):
            raise BillingError("Razorpay needs key id, key secret, webhook secret and plan id")
        self.s = s

    def checkout(self, workspace_id: str, tier: str, email: str) -> dict[str, Any]:
        import httpx

        if tier != "studio":
            raise BillingError("Only the Studio tier can be bought.")
        r = httpx.post(
            f"{self.API}/subscriptions",
            auth=(self.s.razorpay_key_id or "", self.s.razorpay_key_secret or ""),
            json={"plan_id": self.s.razorpay_plan_pro, "total_count": 120, "notes": {"workspace_id": workspace_id}},
            timeout=15,
        )
        if r.status_code >= 400:
            raise BillingError("The payment provider refused the request.")
        sub = r.json()
        return {
            "provider": "razorpay",
            "key_id": self.s.razorpay_key_id,
            "subscription_id": sub["id"],
            "short_url": sub.get("short_url"),
        }

    def parse_webhook(self, body: bytes, headers: dict[str, str]) -> tuple[str, str, str | None] | None:
        sig = headers.get("x-razorpay-signature", "")
        expected = hmac.new((self.s.razorpay_webhook_secret or "").encode(), body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise BillingError("bad signature")
        event = json.loads(body)
        sub = event.get("payload", {}).get("subscription", {}).get("entity", {})
        ws = (sub.get("notes") or {}).get("workspace_id")
        if not ws:
            return None
        kind = event.get("event", "")
        if kind in ("subscription.activated", "subscription.charged", "subscription.resumed"):
            return ws, "studio", sub.get("id")
        if kind in ("subscription.cancelled", "subscription.completed", "subscription.halted", "subscription.paused"):
            return ws, "free", sub.get("id")
        return None


def get_billing(s: Settings) -> BillingProvider:
    if s.billing_provider == "razorpay":
        return RazorpayBilling(s)
    return NoBilling()


def tier_for(name: str, s: Settings) -> Tier:
    if s.billing_provider == "none" and s.env != "test":
        # self-hosted installs have no billing, so no limits
        return TIERS["self_hosted"]
    return TIERS.get(name, TIERS["free"])
