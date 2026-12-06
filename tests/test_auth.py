from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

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
    assert auth_client.get("/auth/me", headers=viewer_headers).json() == {"username": "viewer", "role": "viewer"}


def test_invalid_expired_and_deleted_user_tokens(auth_client, session_factory):
    now = datetime.now(timezone.utc)
    expired = jwt.encode({"sub": "admin", "iat": now - timedelta(hours=1), "exp": now - timedelta(minutes=1)}, "test-only-key-with-at-least-32-bytes", algorithm="HS256")
    assert auth_client.get("/devices", headers={"Authorization": f"Bearer {expired}"}).status_code == 401
    assert auth_client.get("/devices", headers={"Authorization": "Bearer invalid"}).status_code == 401
    token = login(auth_client, "viewer", "viewer-test-password").json()["access_token"]
    with session_factory.begin() as session:
        session.delete(session.get(UserRow, "viewer"))
    assert auth_client.get("/devices", headers={"Authorization": f"Bearer {token}"}).status_code == 401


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
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"
    invalid = login(auth_client, "admin", "sensitive" * 200)
    assert invalid.status_code == 422
    assert "sensitive" not in invalid.text
    monkeypatch.delenv("NETPULSE_JWT_SECRET")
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