import io
import json
import logging
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import events
from app.db import database
from app.main import app
from app.models import AlertResponse, DeviceCreate
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from app.services.device_service import DeviceService
from scripts.seed_devices import seed_devices


pytestmark = pytest.mark.usefixtures("authenticated_admin")


def test_session_factory_uses_temporary_database(session_factory, tmp_path):
    assert database.engine.url.database == str(tmp_path / "test.db")
    assert session_factory.kw["bind"] is database.engine
    assert database.SessionLocal is session_factory


def test_repository_persists_devices_and_alerts_after_commit(session_factory):
    device = DeviceCreate(device_id="RTR-101", name="Router", device_type="router", ip_address="192.0.2.1")
    timestamp = datetime.now(timezone.utc)
    alert = AlertResponse(device_id=device.device_id, message="Device went offline", timestamp=timestamp)
    with session_factory() as session:
        repository = SQLAlchemyDeviceRepository(session)
        assert repository.add_device(device).device_id == device.device_id
        assert repository.get_device(device.device_id).status == "online"
        assert repository.update_status(device.device_id, "offline").status == "offline"
        assert repository.save_alert(alert) == alert
        assert repository.get_device("missing") is None
        assert repository.update_status("missing", "online") is None
        with session_factory() as other_session:
            other_repository = SQLAlchemyDeviceRepository(other_session)
            assert other_repository.list_devices() == []
            assert other_repository.list_alerts() == []
        session.commit()

    with session_factory() as session:
        repository = SQLAlchemyDeviceRepository(session)
        assert repository.list_devices()[0].status == "offline"
        assert str(repository.get_device(device.device_id).ip_address) == "192.0.2.1"
        assert repository.list_alerts() == [alert]


def test_seed_exact_devices_is_idempotent_and_preserves_existing_records(session_factory):
    existing = DeviceCreate(device_id="existing-uuid", name="Existing Device", device_type="server", ip_address="203.0.113.1", status="offline")
    with session_factory.begin() as session:
        SQLAlchemyDeviceRepository(session).add_device(existing)
        assert seed_devices(session) == (15, 0)
    with session_factory.begin() as session:
        assert seed_devices(session) == (0, 15)
    with session_factory() as session:
        repository = SQLAlchemyDeviceRepository(session)
        devices = repository.list_devices()
        assert len(devices) == 16
        assert repository.get_device(existing.device_id).model_dump(exclude={"device_id"}) == existing.model_dump(exclude={"device_id"})
        assert repository.list_alerts() == []
        actual = {(device.name, device.device_type, str(device.ip_address), device.status) for device in devices if device.device_id != existing.device_id}
        assert actual == {
            ("Cisco-Core-Router-01", "router", "192.168.60.11", "online"),
            ("Branch-Router-02", "router", "192.168.60.12", "offline"),
            ("Office-Router-03", "router", "192.168.60.13", "online"),
            ("Edge-Router-04", "router", "192.168.60.14", "online"),
            ("Lab-Router-05", "router", "192.168.60.15", "offline"),
            ("Cisco-Edge-Switch-01", "switch", "10.20.60.21", "online"),
            ("Floor-Switch-02", "switch", "10.20.60.22", "online"),
            ("Branch-Switch-03", "switch", "10.20.60.23", "offline"),
            ("Lab-Switch-04", "switch", "10.20.60.24", "online"),
            ("Access-Switch-05", "switch", "10.20.60.25", "online"),
            ("App-Server-01", "server", "172.16.60.31", "online"),
            ("Database-Server-02", "server", "172.16.60.32", "online"),
            ("Backup-Server-03", "server", "172.16.60.33", "offline"),
            ("File-Server-04", "server", "172.16.60.34", "online"),
            ("Monitoring-Server-05", "server", "172.16.60.35", "online"),
        }


def test_seed_skips_existing_name_or_ip_without_overwriting(session_factory):
    name_match = DeviceCreate(device_id="existing-name", name="Cisco-Core-Router-01", device_type="server", ip_address="203.0.113.2", status="offline")
    ip_match = DeviceCreate(device_id="existing-ip", name="Existing Switch", device_type="server", ip_address="10.20.60.21", status="offline")
    with session_factory.begin() as session:
        repository = SQLAlchemyDeviceRepository(session)
        repository.add_device(name_match)
        repository.add_device(ip_match)
        assert seed_devices(session) == (13, 2)
    with session_factory() as session:
        repository = SQLAlchemyDeviceRepository(session)
        assert repository.get_device(name_match.device_id).model_dump(exclude={"device_id"}) == name_match.model_dump(exclude={"device_id"})
        assert repository.get_device(ip_match.device_id).model_dump(exclude={"device_id"}) == ip_match.model_dump(exclude={"device_id"})
        assert len(repository.list_devices()) == 15
        assert repository.list_alerts() == []


def test_seed_script_runs_directly_and_is_idempotent(tmp_path):
    script = Path(__file__).resolve().parent.parent / "scripts" / "seed_devices.py"
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    first = subprocess.run([sys.executable, str(script)], cwd=tmp_path, env=environment, capture_output=True, text=True, check=True)
    second = subprocess.run([sys.executable, str(script)], cwd=tmp_path, env=environment, capture_output=True, text=True, check=True)
    assert first.stdout.strip() == "Inserted: 15, skipped: 0"
    assert second.stdout.strip() == "Inserted: 0, skipped: 15"


def test_service_status_and_alert_roll_back_together(session_factory):
    device = DeviceCreate(device_id="RTR-101", name="Router", device_type="router", ip_address="192.0.2.1")
    with session_factory.begin() as session:
        DeviceService(SQLAlchemyDeviceRepository(session)).register(device)
    with session_factory() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        service.update_status(device.device_id, "offline")
        assert len(service.list_alerts()) == 1
        session.rollback()
    with session_factory() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        assert service.get(device.device_id).status == "online"
        assert service.list_alerts() == []


def test_get_session_commits_and_closes(monkeypatch):
    session = Mock(spec=Session)
    monkeypatch.setattr(database, "SessionLocal", lambda: session)
    dependency = database.get_session()
    assert next(dependency) is session
    with pytest.raises(StopIteration):
        next(dependency)
    session.commit.assert_called_once_with()
    session.rollback.assert_not_called()
    session.close.assert_called_once_with()


def test_get_session_rolls_back_and_closes_on_exception(monkeypatch):
    session = Mock(spec=Session)
    monkeypatch.setattr(database, "SessionLocal", lambda: session)
    dependency = database.get_session()
    next(dependency)
    with pytest.raises(ValueError, match="failed"):
        dependency.throw(ValueError("failed"))
    session.commit.assert_not_called()
    session.rollback.assert_called_once_with()
    session.close.assert_called_once_with()


def test_get_session_rolls_back_and_closes_on_commit_error(monkeypatch):
    session = Mock(spec=Session)
    session.commit.side_effect = ValueError("commit failed")
    monkeypatch.setattr(database, "SessionLocal", lambda: session)
    dependency = database.get_session()
    next(dependency)
    with pytest.raises(ValueError, match="commit failed"):
        next(dependency)
    session.rollback.assert_called_once_with()
    session.close.assert_called_once_with()


def test_function_scoped_session_commits_before_response(monkeypatch):
    session = Mock(spec=Session)
    session.commit.side_effect = ValueError("commit failed")
    monkeypatch.setattr(database, "SessionLocal", lambda: session)
    test_app = FastAPI()

    @test_app.get("/test")
    def endpoint(request_session: database.SessionDependency):
        return {"status": "ok"}

    with TestClient(test_app, raise_server_exceptions=False) as client:
        response = client.get("/test")
    assert response.status_code == 500
    session.commit.assert_called_once_with()
    session.rollback.assert_called_once_with()
    session.close.assert_called_once_with()


@pytest.fixture
def database_session_override(session_factory):
    previous_overrides = app.dependency_overrides.copy()

    def override_get_session():
        yield from database.get_session()

    app.dependency_overrides[database.get_session] = override_get_session
    try:
        yield
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


@pytest.fixture
def database_client(database_session_override):
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def event_output(database_client, monkeypatch):
    handler = next(handler for handler in logging.getLogger("netpulse").handlers if getattr(handler, "_netpulse_handler", False))
    output = io.StringIO()
    monkeypatch.setattr(handler, "stream", output)
    return output


def test_database_device_list_filters_and_pages(database_client, session_factory):
    with session_factory.begin() as session:
        assert seed_devices(session) == (15, 0)
    response = database_client.get("/devices", headers={"X-Request-ID": "filter-check"})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "filter-check"
    all_devices = response.json()
    assert len(all_devices) == 15
    assert [device["device_id"] for device in all_devices] == sorted(device["device_id"] for device in all_devices)
    offline = database_client.get("/devices", params={"status": "offline"}).json()
    assert len(offline) == 4
    assert all(device["status"] == "offline" for device in offline)
    online = database_client.get("/devices", params={"status": "online"}).json()
    assert len(online) == 11
    assert all(device["status"] == "online" for device in online)
    for device_type in ("router", "switch", "server"):
        typed = database_client.get("/devices", params={"device_type": device_type}).json()
        assert len(typed) == 5
        assert all(device["device_type"] == device_type for device in typed)
    routers = database_client.get("/devices", params={"device_type": "router", "search": "bRaNcH"}).json()
    assert [device["name"] for device in routers] == ["Branch-Router-02"]
    combined = database_client.get("/devices", params={"status": "offline", "device_type": "router", "search": "branch"}).json()
    assert [device["name"] for device in combined] == ["Branch-Router-02"]
    assert database_client.get("/devices", params={"search": "NoSuchDevice"}).json() == []
    page = database_client.get("/devices", params={"limit": 5, "offset": 2}).json()
    assert page == all_devices[2:7]
    assert database_client.get("/devices", params={"offset": 3}).json() == all_devices[3:]
    for params in ({"limit": 0}, {"limit": 101}, {"offset": -1}):
        assert database_client.get("/devices", params=params).status_code == 422


def test_routes_use_the_overridden_session_for_each_request(database_client, monkeypatch):
    original_override = app.dependency_overrides[database.get_session]
    calls = []

    def observed_override():
        calls.append(True)
        yield from original_override()

    monkeypatch.setitem(app.dependency_overrides, database.get_session, observed_override)
    assert database_client.get("/devices").status_code == 200
    assert database_client.get("/devices/summary").status_code == 200
    assert len(calls) == 2


@pytest.mark.parametrize("provided_id", [None, "lab-trace-201", "invalid request id", "x" * 65])
def test_database_request_ids_and_rendered_logs(database_client, event_output, provided_id):
    headers = {"X-Request-ID": provided_id} if provided_id is not None else {}
    response = database_client.get("/devices/RTR-404", headers=headers)
    assert response.status_code == 404
    request_id = response.headers["X-Request-ID"]
    if provided_id == "lab-trace-201":
        assert request_id == provided_id
    else:
        assert re.fullmatch(r"[0-9a-f]{32}", request_id)
    events = [json.loads(line) for line in event_output.getvalue().splitlines()]
    assert [event["event"] for event in events] == ["device_not_found", "request_completed"]
    assert [event["level"] for event in events] == ["warning", "info"]
    for event in events:
        assert event["request_id"] == request_id
        assert datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00")).utcoffset() == timezone.utc.utcoffset(None)
    if provided_id and provided_id != "lab-trace-201":
        assert provided_id not in event_output.getvalue()


def test_request_workflow_events_and_handled_errors(database_client, event_output):
    device = {"device_id": "RTR-101", "name": "password=hidden", "device_type": "router", "ip_address": "192.0.2.1"}
    assert database_client.post("/devices", json=device, headers={"X-Request-ID": "register-1"}).status_code == 201
    assert database_client.patch("/devices/RTR-101/status", json={"status": "offline"}, headers={"X-Request-ID": "update-1"}).status_code == 200
    assert database_client.patch("/devices/RTR-101/status", json={"status": "offline"}, headers={"X-Request-ID": "repeat-1"}).status_code == 200
    assert database_client.get("/devices/RTR-404?token=secret-value", headers={"X-Request-ID": "missing-1"}).status_code == 404
    assert database_client.post("/devices", json=device, headers={"X-Request-ID": "duplicate-1"}).status_code == 409

    events = [json.loads(line) for line in event_output.getvalue().splitlines()]
    grouped = {request_id: [event for event in events if event["request_id"] == request_id] for request_id in ("register-1", "update-1", "repeat-1", "missing-1", "duplicate-1")}
    assert [event["event"] for event in grouped["register-1"]] == ["device_registration_requested", "device_registered", "request_completed"]
    assert [event["event"] for event in grouped["update-1"]] == ["device_status_changed", "offline_alert_created", "request_completed"]
    assert [event["event"] for event in grouped["repeat-1"]] == ["request_completed"]
    assert [event["event"] for event in grouped["missing-1"]] == ["device_not_found", "request_completed"]
    assert [event["event"] for event in grouped["duplicate-1"]] == ["device_registration_requested", "device_already_exists", "request_completed"]
    for request_id, status_code in (("register-1", 201), ("update-1", 200), ("repeat-1", 200), ("missing-1", 404), ("duplicate-1", 409)):
        completed = [event for event in grouped[request_id] if event["event"] == "request_completed"]
        assert len(completed) == 1
        assert completed[0]["status_code"] == status_code
        assert completed[0]["duration_ms"] >= 0
    assert grouped["missing-1"][0]["level"] == "warning"
    assert grouped["missing-1"][0]["error_type"] == "DeviceNotFoundError"
    assert grouped["missing-1"][0]["device_id"] == "RTR-404"
    assert grouped["missing-1"][-1]["path"] == "/devices/{device_id}"
    assert grouped["duplicate-1"][1]["level"] == "warning"
    assert grouped["duplicate-1"][1]["error_type"] == "DeviceAlreadyExistsError"
    assert "secret-value" not in event_output.getvalue()
    assert "password=hidden" not in event_output.getvalue()


def test_completion_logs_validation_and_unmatched_paths_without_queries(database_client, event_output):
    invalid = database_client.post("/devices?token=secret-value", json={"name": "password=hidden"}, headers={"X-Request-ID": "invalid-1"})
    missing = database_client.get("/not-a-route?token=secret-value", headers={"X-Request-ID": "unmatched-1"})
    assert invalid.status_code == 422
    assert missing.status_code == 404
    events = [json.loads(line) for line in event_output.getvalue().splitlines()]
    assert [(event["event"], event["request_id"], event["method"], event["path"], event["status_code"]) for event in events] == [
        ("request_completed", "invalid-1", "POST", "/devices", 422),
        ("request_completed", "unmatched-1", "GET", "/not-a-route", 404),
    ]
    assert "secret-value" not in event_output.getvalue()
    assert "password=hidden" not in event_output.getvalue()


def test_database_api_commits_and_preserves_contract(database_client, session_factory):
    device = {"device_id": "RTR-101", "name": "Router", "device_type": "router", "ip_address": "192.0.2.1", "status": "online"}
    assert database_client.post("/devices", json=device).status_code == 201
    assert database_client.post("/devices", json=device).status_code == 409
    assert database_client.get("/devices/missing").status_code == 404
    assert database_client.post("/devices", json={**device, "device_id": "bad", "ip_address": "invalid"}).status_code == 422
    assert database_client.patch("/devices/RTR-101/status", json={"status": "offline"}).status_code == 200
    assert database_client.patch("/devices/RTR-101/status", json={"status": "offline"}).status_code == 200
    assert database_client.get("/devices/summary").json() == {
        "total_devices": 1,
        "online_count": 0,
        "offline_count": 1,
        "device_types": ["router"],
    }
    alerts = database_client.get("/alerts").json()
    assert len(alerts) == 1
    assert alerts[0]["device_id"] == "RTR-101"
    assert database_client.get("/devices/RTR-101/probe").json() == {
        "device_id": "RTR-101", "reachable": True, "simulated": True,
    }
    assert database_client.get("/alerts").json() == alerts
    assert database_client.get("/devices/RTR-101").json()["status"] == "offline"
    with session_factory() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        assert service.get("RTR-101").status == "offline"
        assert len(service.list_alerts()) == 1


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"name": ""}, "name"),
        ({"device_type": "printer"}, "device_type"),
        ({"ip_address": "256.0.0.1"}, "ip_address"),
        ({"ip_address": "2001:db8::1"}, "ip_address"),
    ],
)
def test_registration_validation_reports_invalid_field(database_client, changes, field):
    device = {"device_id": "RTR-1", "name": "Router", "device_type": "router", "ip_address": "192.0.2.1"}
    response = database_client.post("/devices", json={**device, **changes}, headers={"X-Request-ID": "validation-check"})
    assert response.status_code == 422
    assert response.headers["X-Request-ID"] == "validation-check"
    assert any(error["loc"][-1] == field and error["msg"] for error in response.json()["detail"])
    assert database_client.get("/devices").json() == []


def test_registration_persists_and_duplicate_id_preserves_existing_device(database_client, session_factory):
    device = {"device_id": "RTR-1", "name": "Router", "device_type": "router", "ip_address": "192.0.2.1"}
    response = database_client.post("/devices", json=device, headers={"X-Request-ID": "register-check"})
    assert response.status_code == 201
    assert response.headers["X-Request-ID"] == "register-check"
    assert response.json() == {**device, "status": "online"}

    duplicate = database_client.post("/devices", json={**device, "name": "Other", "ip_address": "192.0.2.2"})
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "Device RTR-1 already exists"}
    with session_factory() as session:
        persisted = SQLAlchemyDeviceRepository(session).get_device("RTR-1")
        assert persisted.model_dump(mode="json") == {**device, "status": "online"}


def test_database_api_keeps_data_across_app_lifespans(session_factory, database_session_override):
    device = {"device_id": "RTR-101", "name": "Router", "device_type": "router", "ip_address": "192.0.2.1"}
    with TestClient(app) as client:
        assert client.post("/devices", json=device).status_code == 201
        assert client.patch("/devices/RTR-101/status", json={"status": "offline"}).status_code == 200
    with TestClient(app) as client:
        assert client.get("/devices/RTR-101").json()["status"] == "offline"
        assert len(client.get("/alerts").json()) == 1


def test_request_rolls_back_status_and_alert_together(database_client, session_factory, monkeypatch, event_output):
    device = {"device_id": "RTR-101", "name": "Router", "device_type": "router", "ip_address": "192.0.2.1"}
    assert database_client.post("/devices", json=device).status_code == 201
    original_create_alert = events.create_offline_alert

    def create_alert_then_fail(repository, device_id):
        original_create_alert(repository, device_id)
        repository._session.flush()
        raise RuntimeError("password=secret-token sqlite://user:password@host/db")

    monkeypatch.setattr(events, "create_offline_alert", create_alert_then_fail)
    response = database_client.patch("/devices/RTR-101/status", json={"status": "offline"}, headers={"X-Request-ID": "rollback-1"})
    assert response.status_code == 500
    assert response.headers["X-Request-ID"] == "rollback-1"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert response.headers["Cache-Control"] == "no-store"
    request_events = [event for event in map(json.loads, event_output.getvalue().splitlines()) if event["request_id"] == "rollback-1"]
    failures = [event for event in request_events if event["event"] == "request_failed"]
    completed = [event for event in request_events if event["event"] == "request_completed"]
    assert len(failures) == len(completed) == 1
    assert failures[0]["level"] == "error"
    assert failures[0]["error_type"] == "RuntimeError"
    assert failures[0]["stack_trace"]
    assert completed[0]["status_code"] == 500
    assert completed[0]["path"] == "/devices/{device_id}/status"
    assert "secret-token" not in event_output.getvalue()
    assert "sqlite://" not in event_output.getvalue()
    with session_factory() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        assert service.get("RTR-101").status == "online"
        assert service.list_alerts() == []