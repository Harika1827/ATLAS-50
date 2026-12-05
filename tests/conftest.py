"""Shared pytest fixtures using isolated temporary SQLite databases."""

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture(scope="session")
def test_db_path(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("atlas50_db") / "test_atlas50.db"


@pytest.fixture(scope="session")
def client(test_db_path: Path):
    from app.core.config import get_settings
    from app.database.session import reconfigure_engine

    db_url = f"sqlite:///{test_db_path}"
    os.environ["DATABASE_URL"] = db_url
    get_settings.cache_clear()
    reconfigure_engine(db_url)

    from app.main import create_app

    app = create_app()
    with TestClient(app) as c:
        yield c


def get_auth_headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def admin_headers(client: TestClient) -> dict[str, str]:
    return get_auth_headers(client, "admin", "AtlasAdmin!2026")


@pytest.fixture(scope="session")
def reviewer_headers(client: TestClient) -> dict[str, str]:
    return get_auth_headers(client, "reviewer", "AtlasReview!2026")


@pytest.fixture(scope="session")
def analyst_headers(client: TestClient) -> dict[str, str]:
    return get_auth_headers(client, "analyst", "AtlasAnalyst!2026")


@pytest.fixture(scope="session")
def viewer_headers(client: TestClient) -> dict[str, str]:
    return get_auth_headers(client, "viewer", "AtlasViewer!2026")
