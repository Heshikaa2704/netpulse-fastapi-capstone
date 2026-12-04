import io
import json
import logging
from datetime import timezone

import pytest
import structlog

from app.models import DeviceCreate
from app.logging_config import configure_logging
from app.repositories.device_repository import InMemoryDeviceRepository
from app.services.device_service import DEFAULT_PAGE_SIZE, DeviceAlreadyExistsError, DeviceNotFoundError, DeviceService


@pytest.fixture
def service():
    return DeviceService(InMemoryDeviceRepository())


@pytest.fixture
def device():
    return DeviceCreate(
        device_id="RTR-101",
        name="Branch Router",
        device_type="router",
        ip_address="192.168.10.1",
    )


def test_register_device(service, device):
    registered = service.register(device)
    assert registered.device_id == device.device_id
    assert registered.name == device.name
    assert registered.status == "online"
    assert service.get(device.device_id) == registered
    assert service.list() == [registered]


def test_offset_without_limit_uses_default_page_size(service):
    for index in reversed(range(DEFAULT_PAGE_SIZE + 3)):
        service.register(DeviceCreate(
            device_id=f"RTR-{index:03d}",
            name=f"Router {index}",
            device_type="router",
            ip_address=f"192.0.2.{index + 1}",
        ))
    assert len(service.list()) == DEFAULT_PAGE_SIZE + 3
    assert [device.device_id for device in service.list(offset=1)] == [
        f"RTR-{index:03d}" for index in range(1, DEFAULT_PAGE_SIZE + 1)
    ]
    assert len(service.list(offset=0)) == DEFAULT_PAGE_SIZE


def test_summary_for_empty_repository(service):
    assert service.get_device_summary().model_dump() == {
        "total_devices": 0,
        "online_count": 0,
        "offline_count": 0,
        "device_types": [],
    }


def test_summary_counts_statuses_and_sorts_unique_types(service, device):
    service.register(DeviceCreate(
        device_id="SWT-101",
        name="Branch Switch",
        device_type="switch",
        ip_address="192.168.10.2",
    ))
    service.register(DeviceCreate(
        device_id="SRV-101",
        name="Branch Server",
        device_type="server",
        ip_address="192.168.10.4",
    ))
    service.register(device)
    service.register(DeviceCreate(
        device_id="RTR-102",
        name="Backup Router",
        device_type="router",
        ip_address="192.168.10.3",
        status="offline",
    ))

    summary = service.get_device_summary()
    assert summary.model_dump() == {
        "total_devices": 4,
        "online_count": 3,
        "offline_count": 1,
        "device_types": ["router", "server", "switch"],
    }


def test_register_duplicate_id_raises(service, device):
    service.register(device)
    with pytest.raises(DeviceAlreadyExistsError):
        service.register(device)
    assert len(service.list()) == 1


def test_missing_device_raises(service):
    with pytest.raises(DeviceNotFoundError):
        service.get("RTR-404")
    with pytest.raises(DeviceNotFoundError):
        service.update_status("RTR-404", "offline")
    assert service.list_alerts() == []


def test_initial_offline_registration_has_no_alert(service, device):
    service.register(device.model_copy(update={"status": "offline"}))
    assert service.get(device.device_id).status == "offline"
    assert service.list_alerts() == []


def test_online_to_offline_creates_one_alert(service, device):
    service.register(device)
    updated = service.update_status(device.device_id, "offline")
    alerts = service.list_alerts()
    assert updated.status == "offline"
    assert len(alerts) == 1
    assert alerts[0].device_id == device.device_id
    assert "offline" in alerts[0].message
    assert alerts[0].timestamp.utcoffset() == timezone.utc.utcoffset(None)


def test_repeated_offline_does_not_create_another_alert(service, device):
    service.register(device)
    service.update_status(device.device_id, "offline")
    service.update_status(device.device_id, "offline")
    assert len(service.list_alerts()) == 1


def test_logging_configuration_is_idempotent_and_preserves_uvicorn_handlers():
    netpulse_logger = logging.getLogger("netpulse")
    uvicorn_logger = logging.getLogger("uvicorn")
    original_uvicorn_handlers = list(uvicorn_logger.handlers)
    configure_logging()
    configured_handlers = list(netpulse_logger.handlers)
    configure_logging()
    assert netpulse_logger.level == logging.INFO
    assert netpulse_logger.handlers == configured_handlers
    assert uvicorn_logger.handlers == original_uvicorn_handlers


def test_application_handler_emits_one_json_line_per_event(service, device, monkeypatch):
    configure_logging()
    handler = next(handler for handler in logging.getLogger("netpulse").handlers if getattr(handler, "_netpulse_handler", False))
    output = io.StringIO()
    monkeypatch.setattr(handler, "stream", output)
    service.register(device)
    service.update_status(device.device_id, "offline")
    events = [json.loads(line) for line in output.getvalue().splitlines()]
    assert [event["event"] for event in events] == ["device_registered", "device_status_changed", "offline_alert_created"]
    assert [event["level"] for event in events] == ["info", "info", "info"]
    assert all(event["timestamp"].endswith("Z") for event in events)


def test_rendered_json_redacts_exact_sensitive_field_names(monkeypatch):
    configure_logging()
    handler = next(handler for handler in logging.getLogger("netpulse").handlers if getattr(handler, "_netpulse_handler", False))
    output = io.StringIO()
    monkeypatch.setattr(handler, "stream", output)
    structlog.get_logger("netpulse.redaction_test").info(
        "redaction_demo",
        token="DEMO-DO-NOT-USE",
        PASSWORD="DEMO-PASSWORD",
        Api_Key="DEMO-KEY",
        AUTHORIZATION="DEMO-AUTH",
        Secret="DEMO-SECRET",
        device_id="RTR-TEST",
        token_count=2,
    )
    event = json.loads(output.getvalue())
    assert all(event[key] == "***" for key in ("token", "PASSWORD", "Api_Key", "AUTHORIZATION", "Secret"))
    assert event["device_id"] == "RTR-TEST"
    assert event["token_count"] == 2
    assert "DEMO-DO-NOT-USE" not in output.getvalue()


def test_registration_and_missing_device_log_safe_events(service, device, caplog, monkeypatch):
    service_logger = logging.getLogger("netpulse.device_service")
    monkeypatch.setattr(service_logger, "propagate", False)
    service_logger.addHandler(caplog.handler)
    try:
        caplog.set_level(logging.INFO, logger=service_logger.name)
        service.register(device.model_copy(update={"name": "password=hidden"}))
        with pytest.raises(DeviceNotFoundError):
            service.get("RTR-404")
    finally:
        service_logger.removeHandler(caplog.handler)
    events = [json.loads(record.getMessage()) for record in caplog.records]
    assert [(event["level"], event["event"], event["device_id"]) for event in events] == [
        ("info", "device_registered", "RTR-101"),
    ]
    assert all(event["timestamp"] for event in events)
    assert "password=hidden" not in caplog.text


def test_untrusted_device_ids_are_redacted_from_logs(service, device, caplog, monkeypatch):
    service_logger = logging.getLogger("netpulse.device_service")
    monkeypatch.setattr(service_logger, "propagate", False)
    service_logger.addHandler(caplog.handler)
    try:
        caplog.set_level(logging.INFO, logger=service_logger.name)
        service.register(device.model_copy(update={"device_id": "secret-token\nforged-log"}))
        with pytest.raises(DeviceNotFoundError):
            service.get("password=hidden")
    finally:
        service_logger.removeHandler(caplog.handler)
    assert [(event["event"], event["device_id"]) for event in map(json.loads, (record.getMessage() for record in caplog.records))] == [
        ("device_registered", "<redacted>"),
    ]