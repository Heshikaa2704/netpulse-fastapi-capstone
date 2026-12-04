from datetime import timezone

import pytest

from app.models import DeviceCreate
from app.repositories.device_repository import InMemoryDeviceRepository
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError, DeviceService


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