from fastapi.testclient import TestClient


def test_signup_sets_session_and_workspace(client, user):
    assert user["workspace"]["tier"] == "free"
    me = client.get("/api/me").json()
    assert me["user"]["email"] == "asha@example.com"


def test_duplicate_signup_refused(client, user):
    r = client.post("/api/auth/signup", json={"email": "ASHA@example.com", "name": "A", "password": "another password"})
    assert r.status_code == 409


def test_short_password_refused(client):
    r = client.post("/api/auth/signup", json={"email": "b@example.org", "name": "B", "password": "short"})
    assert r.status_code == 422


def test_login_logout(client, user):
    client.post("/api/auth/logout")
    assert client.get("/api/me").status_code == 401
    bad = client.post("/api/auth/login", json={"email": "asha@example.com", "password": "wrong password!"})
    assert bad.status_code == 401
    ok = client.post("/api/auth/login", json={"email": "asha@example.com", "password": "correct horse battery"})
    assert ok.status_code == 200
    assert client.get("/api/me").status_code == 200


def test_login_is_throttled(client, user):
    for _ in range(10):
        client.post("/api/auth/login", json={"email": "asha@example.com", "password": "wrong password!"})
    r = client.post("/api/auth/login", json={"email": "asha@example.com", "password": "correct horse battery"})
    assert r.status_code == 429


def test_cookie_writes_need_csrf_header(app, user, client):
    raw = TestClient(app, cookies=client.cookies)
    r = raw.post("/api/projects", json={"name": "No header"})
    assert r.status_code == 403
    assert raw.get("/api/projects").status_code == 200


def test_api_tokens(app, client, user):
    created = client.post("/api/tokens", json={"name": "Claude skill"}).json()
    token = created["token"]
    assert token.startswith("plt_")
    bare = TestClient(app)
    h = {"Authorization": f"Bearer {token}"}
    # bearer tokens need no CSRF header
    assert bare.post("/api/projects", json={"name": "Via token"}, headers=h).status_code == 201
    assert [t["name"] for t in client.get("/api/tokens").json()] == ["Claude skill"]
    client.delete(f"/api/tokens/{created['id']}")
    assert bare.get("/api/projects", headers=h).status_code == 401
    assert bare.get("/api/projects", headers={"Authorization": "Bearer plt_nonsense"}).status_code == 401


def test_workspace_branding(client, user):
    r = client.patch("/api/workspace", json={"brand_name": "Northlight Interiors", "brand_color": "#aa5500"})
    assert r.status_code == 200 and r.json()["brand_color"] == "#aa5500"
    assert client.patch("/api/workspace", json={"brand_color": "orange"}).status_code == 422
