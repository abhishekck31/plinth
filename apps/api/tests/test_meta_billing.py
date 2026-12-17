import hashlib
import hmac
import json

from plinth_api.billing import RazorpayBilling
from plinth_api.config import Settings


def test_meta_and_validate(client, duplex):
    m = client.get("/api/meta").json()
    assert "bed" in m["furniture"] and "living" in m["room_types"]
    ok = client.post("/api/plans/validate", json=duplex).json()
    assert ok["ok"] is True
    bad = client.post("/api/plans/validate", json={"name": "x"}).json()
    assert bad["ok"] is False
    svg = client.post("/api/plans/preview.svg", json=duplex)
    assert svg.headers["content-type"].startswith("image/svg+xml")


def test_health(client):
    assert client.get("/api/healthz").json()["status"] == "ok"
    assert client.get("/api/readyz").json()["ready"] is True


def test_billing_not_configured(client, user):
    assert client.post("/api/billing/checkout", json={}).status_code == 501


def test_razorpay_webhook_signature():
    s = Settings(
        secret_key="x" * 40,
        billing_provider="razorpay",
        razorpay_key_id="k",
        razorpay_key_secret="s",
        razorpay_webhook_secret="whsec",
        razorpay_plan_pro="plan_1",
    )
    rz = RazorpayBilling(s)
    event = {
        "event": "subscription.activated",
        "payload": {"subscription": {"entity": {"id": "sub_1", "notes": {"workspace_id": "ws1"}}}},
    }
    body = json.dumps(event).encode()
    sig = hmac.new(b"whsec", body, hashlib.sha256).hexdigest()
    assert rz.parse_webhook(body, {"x-razorpay-signature": sig}) == ("ws1", "studio", "sub_1")
    try:
        rz.parse_webhook(body, {"x-razorpay-signature": "0" * 64})
        raise AssertionError("bad signature accepted")
    except Exception as e:
        assert "signature" in str(e)
