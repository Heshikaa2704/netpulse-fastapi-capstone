from __future__ import annotations

from app import events
from app.models import AlertResponse, DeviceCreate, DeviceResponse, DeviceStatus
from app.repositories.device_repository import InMemoryDeviceRepository


class DeviceAlreadyExistsError(Exception):
    pass


class DeviceNotFoundError(Exception):
    pass


class DeviceService:
    def __init__(self, repository: InMemoryDeviceRepository) -> None:
        self._repository = repository

    def register(self, data: DeviceCreate) -> DeviceResponse:
        if self._repository.get_device(data.device_id) is not None:
            raise DeviceAlreadyExistsError(f"Device {data.device_id} already exists")
        return self._repository.add_device(data)

    def list(self) -> list[DeviceResponse]:
        return self._repository.list_devices()

    def get(self, device_id: str) -> DeviceResponse:
        device = self._repository.get_device(device_id)
        if device is None:
            raise DeviceNotFoundError(f"Device {device_id} not found")
        return device

    def update_status(self, device_id: str, status: DeviceStatus) -> DeviceResponse:
        device = self.get(device_id)
        updated = self._repository.update_status(device_id, status)
        if updated is None:
            raise DeviceNotFoundError(f"Device {device_id} not found")
        if device.status == "online" and updated.status == "offline":
            events.create_offline_alert(self._repository, device_id)
        return updated

    def list_alerts(self) -> list[AlertResponse]:
        return self._repository.list_alerts()