import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Importing app.main builds a default app; point it at a throwaway DB, never the real one.
os.environ.setdefault("DATABASE_URL", "sqlite:///" + str(ROOT / ".pytest_cache" / "import.db"))
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-pytest-only-0123456789")

from fastapi.testclient import TestClient  # noqa: E402

from app.auth import create_or_update_admin  # noqa: E402
from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

ADMIN_USER = "shopadmin"
ADMIN_PASS = "Correct-Horse-42!"


def make_settings(tmp_path: Path, **overrides) -> Settings:
    values = dict(
        app_env="development",
        secret_key="test-secret-key-for-pytest-only-0123456789",
        database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        public_base_url="https://masala-markt.example",
        register_rate_limit=1000,
        login_rate_limit=1000,
        admin_username=None,
        admin_password=None,
        _env_file=None,
    )
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path)


@pytest.fixture
def app(settings):
    application = create_app(settings)
    with application.state.session_factory() as db:
        create_or_update_admin(db, ADMIN_USER, ADMIN_PASS, allow_update=False)
    yield application
    application.state.engine.dispose()


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


def extract_csrf(html: str) -> str:
    match = re.search(r'name="csrf[-_]token"[^>]*(?:value|content)="([^"]+)"', html)
    assert match, "CSRF token not found in page"
    return match.group(1)


def login(client: TestClient, username: str = ADMIN_USER, password: str = ADMIN_PASS):
    page = client.get("/admin/login")
    token = extract_csrf(page.text)
    return client.post(
        "/admin/login",
        data={"username": username, "password": password, "csrf_token": token},
        follow_redirects=False,
    )


@pytest.fixture
def admin_client(client):
    response = login(client)
    assert response.status_code == 303
    dashboard = client.get("/admin/dashboard")
    client.headers["X-CSRF-Token"] = extract_csrf(dashboard.text)
    return client


def register(client: TestClient, name="Ayesha Khan", number="+49 151 23456789", consent=True):
    return client.post(
        "/api/register",
        json={"full_name": name, "whatsapp_number": number, "privacy_consent": consent},
    )
