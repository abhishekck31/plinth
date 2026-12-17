from fastapi.testclient import TestClient


def make_project(client, plan=None, name="Rao residence"):
    r = client.post("/api/projects", json={"name": name, "client_name": "Mr Rao", "plan": plan})
    assert r.status_code == 201, r.text
    return r.json()


def test_create_with_plan_and_summary(client, user, duplex):
    p = make_project(client, duplex)
    assert p["latest_version"] == 1
    assert p["summary"]["room_area_m2"] > 100
    assert client.get("/api/projects").json()[0]["id"] == p["id"]


def test_plan_versions(client, user, duplex):
    p = make_project(client, duplex)
    same = client.put(f"/api/projects/{p['id']}/plan", json={"plan": duplex}).json()
    assert same["version"]["number"] == 1  # unchanged plan makes no new version
    duplex["name"] = "Renamed"
    v2 = client.put(f"/api/projects/{p['id']}/plan", json={"plan": duplex, "message": "rename"}).json()
    assert v2["version"]["number"] == 2
    versions = client.get(f"/api/projects/{p['id']}/versions").json()
    assert [v["number"] for v in versions] == [2, 1]
    old = client.get(f"/api/projects/{p['id']}/plan", params={"version": 1}).json()
    assert old["plan"]["name"] != "Renamed"


def test_schema_errors_refused_plan_errors_kept(client, user, duplex):
    p = make_project(client)
    r = client.put(f"/api/projects/{p['id']}/plan", json={"plan": {"name": "x"}})
    assert r.status_code == 422
    duplex["levels"][0]["walls"][0]["openings"] = [{"id": "bad", "type": "window", "offset": 99, "width": 1}]
    saved = client.put(f"/api/projects/{p['id']}/plan", json={"plan": duplex}).json()
    assert saved["version"]["valid"] is False
    assert any(i["code"] == "opening_outside_wall" for i in saved["version"]["issues"])
    assert client.post(f"/api/projects/{p['id']}/builds", json={}).status_code == 409


def test_build_flow_and_artifacts(client, user, duplex):
    p = make_project(client, duplex)
    b = client.post(f"/api/projects/{p['id']}/builds", json={"furniture": False}).json()
    assert b["status"] == "succeeded", b  # inline queue runs it straight away
    assert b["stats"]["furniture"] is False
    glb = client.get(b["model_url"])
    assert glb.status_code == 200 and glb.content.startswith(b"glTF")
    assert glb.headers["content-type"] == "model/gltf-binary"
    assert client.get(b["manifest_url"]).json()["name"] == duplex["name"]
    assert client.get(f"/api/projects/{p['id']}").json()["latest_build"]["id"] == b["id"]


def test_failed_build_reports_error(client, user, duplex):
    duplex["name"] = "explode"
    p = make_project(client, duplex)
    b = client.post(f"/api/projects/{p['id']}/builds", json={}).json()
    assert b["status"] == "failed"
    assert "something broke" in b["error"]
    assert b["model_url"] is None


def test_share_link_lifecycle(app, client, user, duplex):
    p = make_project(client, duplex)
    client.post(f"/api/projects/{p['id']}/builds", json={})
    share = client.post(f"/api/projects/{p['id']}/share", params={"enabled": True}).json()
    assert share["url"].startswith("https://plinth.test/s/")
    public = TestClient(app)  # no session
    page = public.get(f"/api/share/{share['token']}")
    assert page.status_code == 200
    body = page.json()
    assert body["project"] == "Rao residence" and body["model_url"]
    assert "stats" not in body["manifest"]
    assert public.get(body["model_url"]).content.startswith(b"glTF")
    rotated = client.post(f"/api/projects/{p['id']}/share", params={"enabled": True, "rotate": True}).json()
    assert public.get(f"/api/share/{share['token']}").status_code == 404
    assert public.get(f"/api/share/{rotated['token']}").status_code == 200
    client.post(f"/api/projects/{p['id']}/share", params={"enabled": False})
    assert public.get(f"/api/share/{rotated['token']}").status_code == 404


def test_projects_are_private_to_their_workspace(app, client, user, duplex):
    p = make_project(client, duplex)
    other = TestClient(app)
    other.post(
        "/api/auth/signup", json={"email": "ravi@example.org", "name": "Ravi", "password": "another long password"}
    )
    h = {"x-plinth-csrf": "1"}
    assert other.get(f"/api/projects/{p['id']}").status_code == 404
    assert other.put(f"/api/projects/{p['id']}/plan", json={"plan": duplex}, headers=h).status_code == 404
    assert other.get("/api/projects").json() == []


def test_free_tier_project_limit(client, user):
    for i in range(3):
        make_project(client, name=f"P{i}")
    r = client.post("/api/projects", json={"name": "P4"})
    assert r.status_code == 402
    assert client.get("/api/billing").json()["usage"]["projects"] == 3


def test_underlay_upload_checks_type(client, user):
    p = make_project(client)
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
    r = client.put(f"/api/projects/{p['id']}/underlay", files={"file": ("plan.png", png, "image/png")})
    assert r.status_code == 204
    assert client.get(f"/api/projects/{p['id']}/underlay").content == png
    bad = client.put(f"/api/projects/{p['id']}/underlay", files={"file": ("x.png", b"<svg/>", "image/png")})
    assert bad.status_code == 415


def test_delete_project_removes_artifacts(client, user, duplex, settings):
    from pathlib import Path

    p = make_project(client, duplex)
    client.post(f"/api/projects/{p['id']}/builds", json={})
    folder = Path(settings.storage_dir) / "projects" / p["id"]
    assert folder.is_dir()
    assert client.delete(f"/api/projects/{p['id']}").status_code == 204
    assert not folder.exists()
