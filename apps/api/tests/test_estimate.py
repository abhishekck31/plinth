from fastapi.testclient import TestClient
from test_projects import make_project


def test_estimate_for_any_plan(client, duplex):
    est = client.post("/api/plans/estimate", json={"plan": duplex}).json()
    assert est["currency"] == "INR" and est["total"] > est["subtotal"] > 0
    usd = client.post("/api/plans/estimate", json={"plan": duplex, "rates": {"currency": "USD", "door": 900}}).json()
    assert usd["currency"] == "USD"
    assert {ln["rate"] for ln in usd["lines"] if ln["code"] == "DR"} == {900}
    csv = client.post("/api/plans/estimate", params={"format": "csv"}, json={"plan": duplex})
    assert csv.headers["content-type"].startswith("text/csv") and csv.text.startswith("Code,Item")
    bad = client.post("/api/plans/estimate", json={"plan": {"name": "x"}})
    assert bad.status_code == 422


def test_project_estimate_uses_the_workspace_rates(client, user, duplex):
    p = make_project(client, duplex)
    default = client.get(f"/api/projects/{p['id']}/estimate").json()
    r = client.patch("/api/workspace", json={"rates": {"currency": "INR", "masonry": 9000}})
    assert r.status_code == 200 and r.json()["rates"]["masonry"] == 9000
    mine = client.get(f"/api/projects/{p['id']}/estimate").json()
    assert {ln["rate"] for ln in mine["lines"] if ln["code"] == "MS"} == {9000}
    assert mine["total"] > default["total"]
    csv = client.get(f"/api/projects/{p['id']}/estimate", params={"format": "csv"})
    assert "attachment" in csv.headers["content-disposition"]


def test_project_without_plan_has_no_estimate(client, user):
    p = make_project(client)
    assert client.get(f"/api/projects/{p['id']}/estimate").status_code == 404


def test_quote_on_share_link_only_when_turned_on(app, client, user, duplex):
    p = make_project(client, duplex)
    share = client.post(f"/api/projects/{p['id']}/share", params={"enabled": True}).json()
    public = TestClient(app)
    assert public.get(f"/api/share/{share['token']}").json()["quote"] is None
    r = client.patch(f"/api/projects/{p['id']}", json={"share_quote": True})
    assert r.json()["share_quote"] is True
    quote = public.get(f"/api/share/{share['token']}").json()["quote"]
    assert quote["total"] > 0 and quote["lines"]
    assert "rates" not in quote  # the firm's rate card stays private
