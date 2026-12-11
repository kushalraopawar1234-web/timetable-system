"""Phase 8 auth gate: `REQUIRE_AUTH` middleware and role rules.

These tests deliberately avoid a database. The middleware only touches the DB
after a token has been decoded, so unauthenticated and public-path behaviour is
tested directly. For the role matrix we swap the session factory for a tiny
in-memory double.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import middleware as mw
from app.security import create_access_token


class FakeUser:
    def __init__(self, role: str = "admin") -> None:
        self.id = 1
        self.email = "user@example.edu"
        self.name = "Test User"
        self.role = role
        self.is_active = True


class FakeSession:
    def __init__(self, user: FakeUser) -> None:
        self.user = user

    def get(self, model, pk):  # noqa: ANN001 - signature mirrors SQLAlchemy
        return self.user

    def close(self) -> None:
        pass


class FakeFactory:
    def __init__(self, user: FakeUser) -> None:
        self.user = user

    def __call__(self) -> FakeSession:
        return FakeSession(self.user)


def build_app(require_auth: bool = True) -> FastAPI:
    app = FastAPI()
    mw.install_auth_middleware(app)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/v1/health")
    def api_health():
        return {"status": "ok"}

    @app.post("/api/v1/auth/login")
    def login():
        return {"access_token": "x"}

    @app.get("/viewer")
    def viewer():
        return {"page": "viewer"}

    @app.get("/api/v1/departments")
    def list_departments():
        return []

    @app.post("/api/v1/departments")
    def create_department():
        return {"ok": True}

    @app.delete("/api/v1/departments/1")
    def delete_department():
        return {"ok": True}

    @app.post("/api/v1/seed/demo")
    def seed_demo():
        return {"ok": True}

    @app.post("/api/v1/auth/users")
    def create_user():
        return {"ok": True}

    @app.get("/api/v1/auth/users")
    def list_users():
        return []

    return app


@pytest.fixture
def auth_on(monkeypatch):
    monkeypatch.setattr(mw, "get_settings", lambda: SimpleNamespace(require_auth=True))


def test_open_api_when_require_auth_is_false(monkeypatch):
    monkeypatch.setattr(mw, "get_settings", lambda: SimpleNamespace(require_auth=False))
    with TestClient(build_app()) as client:
        assert client.get("/api/v1/departments").status_code == 200


def test_missing_token_is_rejected(auth_on):
    with TestClient(build_app()) as client:
        for method, path in [
            ("GET", "/api/v1/departments"),
            ("POST", "/api/v1/departments"),
            ("POST", "/api/v1/seed/demo"),
        ]:
            response = client.request(method, path)
            assert response.status_code == 401, path
            assert response.json()["reasons"][0]["code"] == "NOT_AUTHENTICATED"


def test_invalid_token_is_rejected(auth_on):
    with TestClient(build_app()) as client:
        response = client.get(
            "/api/v1/departments", headers={"Authorization": "Bearer not-a-real-token"}
        )
        assert response.status_code == 401
        assert response.json()["reasons"][0]["code"] == "INVALID_TOKEN"


def test_public_paths_stay_open(auth_on):
    with TestClient(build_app()) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/api/v1/health").status_code == 200
        assert client.post("/api/v1/auth/login").status_code == 200
        # SPA routes are not part of /api/v1 and must render the frontend.
        assert client.get("/viewer").status_code == 200


def test_options_preflight_is_not_blocked(auth_on):
    with TestClient(build_app()) as client:
        response = client.options("/api/v1/departments")
        assert response.status_code != 401


@pytest.mark.parametrize(
    ("role", "method", "path", "expected"),
    [
        # Teachers are read-only.
        ("teacher", "GET", "/api/v1/departments", 200),
        ("teacher", "POST", "/api/v1/departments", 403),
        ("teacher", "DELETE", "/api/v1/departments/1", 403),
        ("teacher", "GET", "/api/v1/auth/users", 403),
        # HODs may write but not delete, reseed or manage users.
        ("hod", "POST", "/api/v1/departments", 200),
        ("hod", "DELETE", "/api/v1/departments/1", 403),
        ("hod", "POST", "/api/v1/seed/demo", 403),
        ("hod", "POST", "/api/v1/auth/users", 403),
        ("hod", "GET", "/api/v1/auth/users", 403),
        # Admins may do everything.
        ("admin", "GET", "/api/v1/departments", 200),
        ("admin", "POST", "/api/v1/departments", 200),
        ("admin", "DELETE", "/api/v1/departments/1", 200),
        ("admin", "POST", "/api/v1/seed/demo", 200),
        ("admin", "GET", "/api/v1/auth/users", 200),
    ],
)
def test_role_matrix(monkeypatch, auth_on, role, method, path, expected):
    user = FakeUser(role)
    monkeypatch.setattr(mw, "get_session_factory", lambda: FakeFactory(user))
    token = create_access_token(user)
    with TestClient(build_app()) as client:
        response = client.request(method, path, headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == expected, response.text


def test_gate_is_installed_on_the_real_app(monkeypatch):
    """The real app factory must install the middleware, not just tests."""
    monkeypatch.setenv("REQUIRE_AUTH", "true")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://postgres.ref:pw@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=require",
    )
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        from app.main import create_app

        # No context manager: skip lifespan so no connection is attempted.
        client = TestClient(create_app())
        response = client.get("/api/v1/departments")
        assert response.status_code == 401
        assert response.json()["reasons"][0]["code"] == "NOT_AUTHENTICATED"
    finally:
        get_settings.cache_clear()
