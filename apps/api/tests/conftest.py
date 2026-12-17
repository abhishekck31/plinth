import json
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from plinth_api.config import Settings
from plinth_api.db import Base, engine
from plinth_api.jobqueue import InlineQueue, set_queue
from plinth_api.main import create_app
from plinth_api.routers import auth as auth_router
from plinth_api.storage import LocalStorage, set_storage

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parents[2] / "examples" / "plans"


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        env="test",
        secret_key="test-secret-key-0123456789-abcdefghij",
        # CI also runs these against Postgres by setting PLINTH_TEST_DATABASE_URL
        database_url=os.environ.get("PLINTH_TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'db.sqlite'}",
        storage="local",
        storage_dir=str(tmp_path / "storage"),
        queue="inline",
        builder_cmd=f"{sys.executable} {HERE / 'fake_builder.py'}",
        public_url="https://plinth.test",
    )


@pytest.fixture
def app(settings):
    application = create_app(settings)
    Base.metadata.drop_all(engine())
    Base.metadata.create_all(engine())
    set_storage(LocalStorage(settings.storage_dir))
    set_queue(InlineQueue())
    auth_router._ATTEMPTS.clear()
    # jobs.run_build reads settings itself
    import plinth_api.jobs as jobs

    jobs.get_settings = lambda: settings  # type: ignore[assignment]
    yield application
    set_storage(None)
    set_queue(None)


class Client(TestClient):
    """A browser-like client: cookie session plus the CSRF header the web app sends."""

    def request(self, method, url, **kw):  # type: ignore[override]
        headers = kw.pop("headers", None) or {}
        headers.setdefault("x-plinth-csrf", "1")
        return super().request(method, url, headers=headers, **kw)


@pytest.fixture
def client(app) -> Client:
    return Client(app)


@pytest.fixture
def user(client) -> dict:
    r = client.post(
        "/api/auth/signup", json={"email": "asha@example.com", "name": "Asha", "password": "correct horse battery"}
    )
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def duplex() -> dict:
    return json.loads((EXAMPLES / "demo-duplex.json").read_text())
