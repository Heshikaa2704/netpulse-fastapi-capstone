from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.db.models import UserRow
from app.main import app
from app.security import password_hasher
from scripts.seed_demo_users import create_missing_users


@pytest.fixture
def auth_client(session_factory, monkeypatch):
    monkeypatch.setenv("NETPULSE_JWT_SECRET", "test-only-key-with-at-least-32-bytes")
    with session_factory.begin() as session:
        session.add_all([
            UserRow(username="admin", password_hash=password_hasher.hash("admin-test-password"), role="admin"),
            UserRow(username="viewer", password_hash=password_hasher.hash("viewer-test-password"), role="viewer"),
        ])
    with TestClient(app) as client:
        yield client


def login(client, username, password):
    return client.post("/auth/login", json={"username": username, "password": password})


def test_login_hashes_and_rejects_bad_credentials(auth_client, session_factory):
    with session_factory() as session:
        stored = session.get(UserRow, "admin").password_hash
        assert stored.startswith("$argon2") and "admin-test-password" not in stored
    assert login(auth_client, "admin", "incorrect").status_code == 401
    assert login(auth_client, "missing", "incorrect").status_code == 401
    response = login(auth_client, "admin", "admin-test-password")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["role"] == "admin"


def test_roles_and_protected_endpoints(auth_client):
    assert auth_client.get("/health").status_code == 200
    assert auth_client.get("/devices").status_code == 401
    assert auth_client.get("/analytics/devices").status_code == 401
    assert auth_client.get("/alerts").status_code == 401
    viewer = login(auth_client, "viewer", "viewer-test-password").json()["access_token"]
    admin = login(auth_client, "admin", "admin-test-password").json()["access_token"]
    viewer_headers = {"Authorization": f"Bearer {viewer}"}
    admin_headers = {"Authorization": f"Bearer {admin}"}
    device = {"device_id": "RTR-1", "name": "Router", "device_type": "router", "ip_address": "192.0.2.1"}
    assert auth_client.get("/devices", headers=viewer_headers).status_code == 200
    assert auth_client.get("/analytics/devices", headers=viewer_headers).status_code == 200
    assert auth_client.post("/devices", json=device, headers=viewer_headers).status_code == 403
    assert auth_client.post("/devices", json=device, headers=admin_headers).status_code == 201
    assert auth_client.patch("/devices/RTR-1/status", json={"status": "offline"}, headers=viewer_headers).status_code == 403
    assert auth_client.patch("/devices/RTR-1/status", json={"status": "offline"}, headers=admin_headers).status_code == 200
    assert len(auth_client.get("/alerts", headers=viewer_headers).json()) == 1
    profile = auth_client.get("/auth/me", headers=viewer_headers).json()
    assert profile["username"] == "viewer" and profile["role"] == "viewer"
    assert profile["is_active"] is True and profile["created_at"].endswith("Z")
    assert set(profile) == {"username", "role", "is_active", "created_at"}


def test_invalid_expired_and_deleted_user_tokens(auth_client, session_factory):
    now = datetime.now(timezone.utc)
    expired = jwt.encode({"sub": "admin", "iat": now - timedelta(hours=1), "exp": now - timedelta(minutes=1)}, "test-only-key-with-at-least-32-bytes", algorithm="HS256")
    assert auth_client.get("/devices", headers={"Authorization": f"Bearer {expired}"}).status_code == 401
    assert auth_client.get("/devices", headers={"Authorization": "Bearer invalid"}).status_code == 401
    token = login(auth_client, "viewer", "viewer-test-password").json()["access_token"]
    with session_factory.begin() as session:
        session.delete(session.get(UserRow, "viewer"))
    assert auth_client.get("/devices", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_inactive_users_cannot_login_or_use_existing_tokens(auth_client, session_factory):
    token = login(auth_client, "viewer", "viewer-test-password").json()["access_token"]
    with session_factory.begin() as session:
        session.get(UserRow, "viewer").is_active = False
    inactive = login(auth_client, "viewer", "viewer-test-password")
    missing = login(auth_client, "missing", "viewer-test-password")
    wrong = login(auth_client, "admin", "wrong-password")
    assert inactive.status_code == missing.status_code == wrong.status_code == 401
    assert inactive.json() == missing.json() == wrong.json()
    assert auth_client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_tampered_token_and_database_user_constraints(auth_client, session_factory):
    token = login(auth_client, "viewer", "viewer-test-password").json()["access_token"]
    header, payload, signature = token.split(".")
    tampered = f"{header}.{payload}.{'A' if signature[0] != 'A' else 'B'}{signature[1:]}"
    assert auth_client.get("/devices", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401
    with session_factory() as session:
        session.add(UserRow(username="viewer", password_hash="hash", role="viewer"))
        with pytest.raises(IntegrityError):
            session.commit()
    with pytest.raises(ValueError):
        UserRow(username="invalid", password_hash="hash", role="owner")


def test_cors_preflight_restricts_origins_methods_and_headers(auth_client):
    allowed = auth_client.options("/devices", headers={
        "Origin": "http://127.0.0.1:5173",
        "Access-Control-Request-Method": "PATCH",
        "Access-Control-Request-Headers": "authorization,content-type",
    })
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
    assert "access-control-allow-credentials" not in allowed.headers
    denied = auth_client.options("/devices", headers={
        "Origin": "https://untrusted.example",
        "Access-Control-Request-Method": "GET",
    })
    assert denied.status_code == 400
    assert "access-control-allow-origin" not in denied.headers
    forbidden_method = auth_client.options("/devices", headers={
        "Origin": "http://127.0.0.1:5173",
        "Access-Control-Request-Method": "DELETE",
    })
    assert forbidden_method.status_code == 400
    forbidden_header = auth_client.options("/devices", headers={
        "Origin": "http://127.0.0.1:5173",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "x-untrusted",
    })
    assert forbidden_header.status_code == 400
    allowed_get = auth_client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert allowed_get.headers["access-control-allow-origin"] == "http://localhost:5173"
    denied_get = auth_client.get("/health", headers={"Origin": "https://untrusted.example"})
    assert "access-control-allow-origin" not in denied_get.headers


@pytest.mark.parametrize("origins", ["*", "https://example.com/path", "http://example.com:invalid", ""])
def test_settings_reject_invalid_cors_origins(monkeypatch, origins):
    monkeypatch.setenv("NETPULSE_CORS_ORIGINS", origins)
    with pytest.raises(ValueError, match="NETPULSE_CORS_ORIGINS"):
        get_settings()


def test_authorization_uses_current_database_role_not_token_claim(auth_client, session_factory):
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {"sub": "viewer", "role": "admin", "iat": now, "exp": now + timedelta(minutes=5)},
        "test-only-key-with-at-least-32-bytes",
        algorithm="HS256",
    )
    headers = {"Authorization": f"Bearer {token}"}
    device = {"device_id": "RTR-1", "name": "Router", "device_type": "router", "ip_address": "192.0.2.1"}
    assert auth_client.post("/devices", json=device, headers=headers).status_code == 403
    with session_factory.begin() as session:
        session.get(UserRow, "viewer").role = "admin"
    assert auth_client.post("/devices", json=device, headers=headers).status_code == 201


def test_security_headers_and_missing_secret(auth_client, monkeypatch):
    response = auth_client.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert response.headers["cache-control"] == "no-store"
    invalid = login(auth_client, "admin", "sensitive" * 200)
    assert invalid.status_code == 422
    assert "sensitive" not in invalid.text
    monkeypatch.delenv("NETPULSE_JWT_SECRET")
    assert login(auth_client, "admin", "admin-test-password").status_code == 503
    monkeypatch.setenv("NETPULSE_JWT_SECRET", "too-short")
    assert login(auth_client, "admin", "admin-test-password").status_code == 503


def test_demo_accounts_are_repeatable_and_preserve_existing_users(session_factory):
    prompts = []

    def prompt(message):
        prompts.append(message)
        return "secure-demo-password"

    with session_factory.begin() as session:
        assert create_missing_users(session, prompt) == ["admin", "viewer"]
    with session_factory.begin() as session:
        original_hash = session.get(UserRow, "admin").password_hash
        assert create_missing_users(session, lambda _: pytest.fail("Existing users should not prompt")) == []
        assert session.get(UserRow, "admin").password_hash == original_hash
        assert session.get(UserRow, "viewer").role == "viewer"
    assert len(prompts) == 4


def test_demo_accounts_accept_environment_passwords_without_overwriting(session_factory, monkeypatch):
    monkeypatch.setenv("NETPULSE_DEMO_ADMIN_PASSWORD", "first-test-password")
    monkeypatch.setenv("NETPULSE_DEMO_VIEWER_PASSWORD", "second-test-password")
    with session_factory.begin() as session:
        assert create_missing_users(session, lambda _: pytest.fail("Environment credentials should not prompt")) == ["admin", "viewer"]
    monkeypatch.setenv("NETPULSE_DEMO_ADMIN_PASSWORD", "different-test-password")
    with session_factory.begin() as session:
        assert create_missing_users(session, lambda _: pytest.fail("Existing users should not prompt")) == []
        assert password_hasher.verify(session.get(UserRow, "admin").password_hash, "first-test-password")


def test_demo_accounts_reject_short_environment_password(session_factory, monkeypatch):
    monkeypatch.setenv("NETPULSE_DEMO_ADMIN_PASSWORD", "short")
    with session_factory.begin() as session:
        with pytest.raises(ValueError, match="12 to 1024"):
            create_missing_users(session)
        assert session.get(UserRow, "admin") is None