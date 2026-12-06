import asyncio
import json
import logging
import re
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request
from starlette.responses import Response
from structlog.contextvars import bind_contextvars, clear_contextvars, get_contextvars

from app.main import app, request_id_middleware
from app.models import AlertResponse, DeviceCreate, StatusUpdate
from app.repositories.device_repository import InMemoryDeviceRepository
from app.routes.devices import get_device_service
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError, DeviceService
from app.services.probe import simulate_device_probe


pytestmark = pytest.mark.usefixtures("authenticated_admin")


@pytest.fixture
def client():
    repository = InMemoryDeviceRepository()
    service = DeviceService(repository)
    app.dependency_overrides[get_device_service] = lambda: service
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_register_and_list_devices(client):
    response = client.post("/devices", json={"device_id": "RTR-1", "name": "Core router", "device_type": "router", "ip_address": "192.0.2.1"})
    assert response.status_code == 201
    device = response.json()
    assert device == {"device_id": "RTR-1", "name": "Core router", "device_type": "router", "ip_address": "192.0.2.1", "status": "online"}
    assert client.get("/devices").json() == [device]
    assert client.get("/devices/RTR-1").json() == device


def test_device_list_filters_search_and_paginates(client):
    devices = [
        {"device_id": "RTR-3", "name": "Branch Router", "device_type": "router", "ip_address": "192.0.2.3", "status": "offline"},
        {"device_id": "RTR-1", "name": "Core Router", "device_type": "router", "ip_address": "192.0.2.1", "status": "online"},
        {"device_id": "SW-2", "name": "Branch Switch", "device_type": "switch", "ip_address": "192.0.2.2", "status": "online"},
    ]
    for device in devices:
        assert client.post("/devices", json=device).status_code == 201

    assert [device["device_id"] for device in client.get("/devices").json()] == ["RTR-1", "RTR-3", "SW-2"]
    assert [device["device_id"] for device in client.get("/devices", params={"status": "offline", "device_type": "router"}).json()] == ["RTR-3"]
    assert [device["device_id"] for device in client.get("/devices", params={"search": "bRaNcH"}).json()] == ["RTR-3", "SW-2"]
    assert [device["device_id"] for device in client.get("/devices", params={"search": "192.0.2.1"}).json()] == ["RTR-1"]
    response = client.get("/devices", params={"limit": 1, "offset": 1}, headers={"X-Request-ID": "list-check"})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "list-check"
    assert [device["device_id"] for device in response.json()] == ["RTR-3"]
    assert client.get("/devices", params={"offset": 99}).json() == []


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"status": "unknown"}, {"device_type": "printer"}])
def test_device_list_rejects_invalid_filters(client, params):
    assert client.get("/devices", params=params).status_code == 422


def test_device_logging_preserves_api_responses(client, caplog, monkeypatch):
    app_logger = logging.getLogger("netpulse")
    app_logger.addHandler(caplog.handler)
    try:
        caplog.set_level(logging.INFO, logger=app_logger.name)
        response = client.post("/devices", json={"device_id": "RTR-1", "name": "Router", "device_type": "router", "ip_address": "192.0.2.1"})
        missing = client.get("/devices/RTR-404")
    finally:
        app_logger.removeHandler(caplog.handler)
    assert response.status_code == 201
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Device RTR-404 not found"}
    assert [(event["event"], event.get("device_id")) for event in map(json.loads, (record.getMessage() for record in caplog.records))] == [
        ("device_registration_requested", "RTR-1"),
        ("device_registered", "RTR-1"),
        ("request_completed", None),
        ("device_not_found", "RTR-404"),
        ("request_completed", None),
    ]


def test_request_ids_are_returned_and_bound_to_json_logs(client, caplog, monkeypatch):
    app_logger = logging.getLogger("netpulse")
    app_logger.addHandler(caplog.handler)
    try:
        caplog.set_level(logging.INFO, logger=app_logger.name)
        first = client.get("/devices/RTR-404", headers={"X-Request-ID": "lab-trace-201"})
        second = client.get("/devices/RTR-405", headers={"X-Request-ID": "lab_trace_202"})
    finally:
        app_logger.removeHandler(caplog.handler)
    assert first.status_code == second.status_code == 404
    assert first.headers["X-Request-ID"] == "lab-trace-201"
    assert second.headers["X-Request-ID"] == "lab_trace_202"
    events = [event for event in map(json.loads, (record.getMessage() for record in caplog.records)) if event["event"] == "device_not_found"]
    assert [event["request_id"] for event in events] == ["lab-trace-201", "lab_trace_202"]
    assert [event["device_id"] for event in events] == ["RTR-404", "RTR-405"]


@pytest.mark.parametrize("provided_id", ["", "contains spaces", "x" * 65, "token=secret"])
def test_invalid_or_missing_request_id_is_replaced(client, provided_id):
    headers = {"X-Request-ID": provided_id} if provided_id else {}
    response = client.get("/health", headers=headers)
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert re.fullmatch(r"[0-9a-f]{32}", response.headers["X-Request-ID"])


def test_invalid_request_id_is_not_logged(client, caplog, monkeypatch):
    app_logger = logging.getLogger("netpulse")
    app_logger.addHandler(caplog.handler)
    try:
        caplog.set_level(logging.INFO, logger=app_logger.name)
        response = client.get("/devices/RTR-404", headers={"X-Request-ID": "token=secret"})
    finally:
        app_logger.removeHandler(caplog.handler)
    event = json.loads(caplog.records[0].getMessage())
    assert response.status_code == 404
    assert event["request_id"] == response.headers["X-Request-ID"]
    assert re.fullmatch(r"[0-9a-f]{32}", event["request_id"])
    assert "token=secret" not in caplog.text


def test_validation_error_includes_request_id(client):
    response = client.post("/devices", json={"device_id": "RTR-1"}, headers={"X-Request-ID": "validation-1"})
    assert response.status_code == 422
    assert response.headers["X-Request-ID"] == "validation-1"


def test_request_context_is_isolated_and_cleared():
    async def exercise():
        bind_contextvars(stale="must-be-cleared")

        async def call_next(request):
            expected_id = request.headers["X-Request-ID"]
            assert get_contextvars() == {"request_id": expected_id}
            await asyncio.sleep(0)
            assert get_contextvars() == {"request_id": expected_id}
            return Response()

        async def make_request(request_id):
            request = Request({"type": "http", "method": "GET", "path": "/health", "headers": [(b"x-request-id", request_id.encode())]})
            response = await request_id_middleware(request, call_next)
            assert response.headers["X-Request-ID"] == request_id
            assert get_contextvars() == {}

        try:
            await asyncio.gather(make_request("request-1"), make_request("request-2"))
        finally:
            clear_contextvars()

    asyncio.run(exercise())


def test_request_context_is_cleared_on_exception():
    async def exercise():
        async def fail(request):
            assert get_contextvars() == {"request_id": "failure-1"}
            raise RuntimeError("failed")

        request = Request({"type": "http", "method": "GET", "path": "/health", "headers": [(b"x-request-id", b"failure-1")]})
        with pytest.raises(RuntimeError, match="failed"):
            await request_id_middleware(request, fail)
        assert get_contextvars() == {}

    asyncio.run(exercise())


def test_health_and_documented_endpoints(client):
    assert client.get("/health").json() == {"status": "ok"}
    paths = client.get("/openapi.json").json()["paths"]
    operations = {(method.upper(), path) for path, methods in paths.items() for method in methods}
    assert operations == {
        ("POST", "/auth/login"),
        ("GET", "/auth/me"),
        ("GET", "/health"),
        ("POST", "/devices"),
        ("GET", "/devices"),
        ("GET", "/devices/summary"),
        ("GET", "/analytics/devices"),
        ("GET", "/devices/{device_id}"),
        ("PATCH", "/devices/{device_id}/status"),
        ("GET", "/devices/{device_id}/probe"),
        ("GET", "/alerts"),
    }


def test_openapi_examples_and_error_responses(client):
    schema = client.get("/openapi.json").json()
    models = schema["components"]["schemas"]
    device_example = models["DeviceCreate"]["examples"][0]
    status_example = models["StatusUpdate"]["examples"][0]
    assert DeviceCreate.model_validate(device_example).device_id == "RTR-101"
    assert StatusUpdate.model_validate(status_example).status == "offline"
    paths = schema["paths"]
    assert {"201", "409"} <= paths["/devices"]["post"]["responses"].keys()
    assert {"200", "404"} <= paths["/devices/{device_id}"]["get"]["responses"].keys()
    assert {"200", "404"} <= paths["/devices/{device_id}/status"]["patch"]["responses"].keys()
    assert {"200", "404"} <= paths["/devices/{device_id}/probe"]["get"]["responses"].keys()


def test_device_summary_route_precedes_dynamic_device_route(client):
    client.post("/devices", json={"device_id": "RTR-1", "name": "Router", "device_type": "router", "ip_address": "192.0.2.1"})
    client.post("/devices", json={"device_id": "SWT-1", "name": "Switch", "device_type": "switch", "ip_address": "192.0.2.2", "status": "offline"})

    summary = client.get("/devices/summary")
    assert summary.status_code == 200
    assert summary.json() == {
        "total_devices": 2,
        "online_count": 1,
        "offline_count": 1,
        "device_types": ["router", "switch"],
    }
    assert client.get("/devices/RTR-1").status_code == 200


def test_offline_transition_calls_alert_hook(client, monkeypatch):
    calls = []
    monkeypatch.setattr("app.events.create_offline_alert", lambda repository, device_id: calls.append((device_id, repository.get_device(device_id).status)))
    client.post("/devices", json={"device_id": "SWT-1", "name": "Switch", "device_type": "switch", "ip_address": "192.0.2.2"})
    assert calls == []
    assert client.patch("/devices/SWT-1/status", json={"status": "offline"}).json()["status"] == "offline"
    client.patch("/devices/SWT-1/status", json={"status": "offline"})
    assert len(calls) == 1
    assert calls[0] == ("SWT-1", "offline")
    client.patch("/devices/SWT-1/status", json={"status": "online"})
    assert len(calls) == 1
    client.patch("/devices/SWT-1/status", json={"status": "offline"})
    assert len(calls) == 2


def test_initial_offline_does_not_create_alert(client, monkeypatch):
    calls = []
    monkeypatch.setattr("app.events.create_offline_alert", lambda repository, device_id: calls.append(device_id))
    response = client.post("/devices", json={"device_id": "SRV-1", "name": "Server", "device_type": "server", "ip_address": "192.0.2.3", "status": "offline"})
    assert response.status_code == 201
    client.patch("/devices/SRV-1/status", json={"status": "offline"})
    assert calls == []
    assert client.get("/alerts").json() == []


def test_offline_transition_records_alert(client):
    online = {"device_id": "RTR-101", "name": "Branch Router", "device_type": "router", "ip_address": "192.168.10.1"}
    offline = {"device_id": "SRV-1", "name": "Server", "device_type": "server", "ip_address": "192.0.2.2", "status": "offline"}
    assert client.post("/devices", json=online).status_code == 201
    assert client.post("/devices", json=offline).status_code == 201
    assert client.patch("/devices/SRV-1/status", json={"status": "offline"}).status_code == 200
    assert client.get("/alerts").json() == []
    assert client.patch("/devices/RTR-101/status", json={"status": "offline"}).status_code == 200
    assert client.patch("/devices/RTR-101/status", json={"status": "offline"}).status_code == 200
    alerts = client.get("/alerts").json()
    assert len(alerts) == 1
    assert alerts[0]["device_id"] == "RTR-101"
    assert alerts[0]["message"] == "Device RTR-101 went offline"
    assert datetime.fromisoformat(alerts[0]["timestamp"]).utcoffset() == timezone.utc.utcoffset(None)
    assert client.patch("/devices/RTR-101/status", json={"status": "online"}).status_code == 200
    assert client.patch("/devices/RTR-101/status", json={"status": "offline"}).status_code == 200
    assert len(client.get("/alerts").json()) == 2


def test_missing_device_and_invalid_input(client):
    response = client.get("/devices/RTR-404")
    assert response.status_code == 404
    assert response.json() == {"detail": "Device RTR-404 not found"}
    response = client.patch("/devices/RTR-404/status", json={"status": "offline"})
    assert response.status_code == 404
    assert response.json() == {"detail": "Device RTR-404 not found"}
    assert client.post("/devices", json={"device_id": "PRN-1", "name": "Bad", "device_type": "printer", "ip_address": "192.0.2.4"}).status_code == 422
    client.post("/devices", json={"device_id": "RTR-1", "name": "Router", "device_type": "router", "ip_address": "192.0.2.1"})
    assert client.patch("/devices/RTR-1/status", json={"status": "unknown"}).status_code == 422


@pytest.mark.parametrize("ip_address", ["256.0.0.1", "not-an-address", "2001:db8::1"])
def test_invalid_ipv4_address(client, ip_address):
    response = client.post("/devices", json={"device_id": "SRV-1", "name": "Server", "device_type": "server", "ip_address": ip_address})
    assert response.status_code == 422


def test_repository_copies_devices():
    repository = InMemoryDeviceRepository()
    data = DeviceCreate(device_id="RTR-1", name="Router", device_type="router", ip_address="192.0.2.1")
    created = repository.add_device(data)
    created.name = "Changed"
    fetched = repository.get_device(created.device_id)
    assert fetched.name == "Router"
    fetched.name = "Changed again"
    listed = repository.list_devices()
    listed[0].name = "Changed in list"
    listed.clear()
    assert repository.get_device(created.device_id).name == "Router"
    updated = repository.update_status(created.device_id, "offline")
    updated.status = "online"
    assert repository.get_device(created.device_id).status == "offline"
    assert repository.update_status("RTR-404", "online") is None
    assert repository.get_device("RTR-404") is None


def test_repository_copies_alerts_and_isolates_instances():
    repository = InMemoryDeviceRepository()
    repository.add_device(DeviceCreate(device_id="RTR-1", name="Router", device_type="router", ip_address="192.0.2.1"))
    alert = AlertResponse(device_id="RTR-1", message="Offline", timestamp=datetime.now(timezone.utc))
    saved = repository.save_alert(alert)
    alert.message = "Changed input"
    saved.message = "Changed output"
    listed = repository.list_alerts()
    assert listed[0].message == "Offline"
    listed[0].message = "Changed list item"
    listed.clear()
    assert repository.list_alerts()[0].message == "Offline"
    other_repository = InMemoryDeviceRepository()
    assert other_repository.list_devices() == []
    assert other_repository.list_alerts() == []


def test_service_duplicate_and_missing_devices():
    service = DeviceService(InMemoryDeviceRepository())
    device = DeviceCreate(device_id="RTR-7", name="Router", device_type="router", ip_address="192.0.2.1")
    service.register(device)
    with pytest.raises(DeviceAlreadyExistsError):
        service.register(device)
    with pytest.raises(DeviceNotFoundError):
        service.get("RTR-404")
    with pytest.raises(DeviceNotFoundError):
        service.update_status("RTR-404", "offline")
    assert service.get("RTR-7").name == "Router"
    assert len(service.list()) == 1


def test_duplicate_device_returns_conflict(client):
    device = {"device_id": "RTR-1", "name": "Router", "device_type": "router", "ip_address": "192.0.2.1"}
    assert client.post("/devices", json=device).status_code == 201
    response = client.post("/devices", json=device)
    assert response.status_code == 409
    assert response.json() == {"detail": "Device RTR-1 already exists"}


def test_simulated_probe_waits_asynchronously(monkeypatch):
    sleep = AsyncMock()
    monkeypatch.setattr("app.services.probe.asyncio.sleep", sleep)
    result = asyncio.run(simulate_device_probe("RTR-1"))
    sleep.assert_awaited_once_with(0.2)
    assert result == {"device_id": "RTR-1", "reachable": True, "simulated": True}


def test_probe_preserves_device_and_alerts(client):
    device = {"device_id": "RTR-1", "name": "Router", "device_type": "router", "ip_address": "192.0.2.1", "status": "offline"}
    assert client.post("/devices", json=device).status_code == 201
    response = client.get("/devices/RTR-1/probe")
    assert response.status_code == 200
    assert response.json() == {"device_id": "RTR-1", "reachable": True, "simulated": True}
    assert client.get("/devices/RTR-1").json() == device
    assert client.get("/alerts").json() == []


def test_probe_missing_device_returns_not_found(client):
    response = client.get("/devices/RTR-404/probe")
    assert response.status_code == 404
    assert response.json() == {"detail": "Device RTR-404 not found"}
    assert client.get("/alerts").json() == []