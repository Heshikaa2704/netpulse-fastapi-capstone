import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import AlertResponse, DeviceCreate, StatusUpdate
from app.repositories.device_repository import InMemoryDeviceRepository
from app.routes.devices import get_device_service
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError, DeviceService
from app.services.probe import simulate_device_probe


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


def test_health_and_documented_endpoints(client):
    assert client.get("/health").json() == {"status": "ok"}
    paths = client.get("/openapi.json").json()["paths"]
    operations = {(method.upper(), path) for path, methods in paths.items() for method in methods}
    assert operations == {
        ("GET", "/health"),
        ("POST", "/devices"),
        ("GET", "/devices"),
        ("GET", "/devices/summary"),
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