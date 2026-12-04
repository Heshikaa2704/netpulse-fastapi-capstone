from datetime import datetime, timezone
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
def database_client():
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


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


def test_database_api_keeps_data_across_app_lifespans(session_factory):
    device = {"device_id": "RTR-101", "name": "Router", "device_type": "router", "ip_address": "192.0.2.1"}
    with TestClient(app) as client:
        assert client.post("/devices", json=device).status_code == 201
        assert client.patch("/devices/RTR-101/status", json={"status": "offline"}).status_code == 200
    with TestClient(app) as client:
        assert client.get("/devices/RTR-101").json()["status"] == "offline"
        assert len(client.get("/alerts").json()) == 1


def test_request_rolls_back_status_and_alert_together(database_client, session_factory, monkeypatch):
    device = {"device_id": "RTR-101", "name": "Router", "device_type": "router", "ip_address": "192.0.2.1"}
    assert database_client.post("/devices", json=device).status_code == 201
    original_create_alert = events.create_offline_alert

    def create_alert_then_fail(repository, device_id):
        original_create_alert(repository, device_id)
        repository._session.flush()
        raise RuntimeError("Injected failure after staging status and alert")

    monkeypatch.setattr(events, "create_offline_alert", create_alert_then_fail)
    response = database_client.patch("/devices/RTR-101/status", json={"status": "offline"})
    assert response.status_code == 500
    with session_factory() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        assert service.get("RTR-101").status == "online"
        assert service.list_alerts() == []