from __future__ import annotations

import structlog

from app import events
from app.logging_config import safe_device_id
from app.models import AlertResponse, DeviceCreate, DeviceResponse, DeviceStatus, DeviceSummary, DeviceType
from app.repositories.contracts import DeviceRepository


logger = structlog.get_logger("netpulse.device_service")
DEFAULT_PAGE_SIZE = 20


class DeviceAlreadyExistsError(Exception):
    def __init__(self, device_id: str) -> None:
        self.device_id = device_id
        super().__init__(f"Device {device_id} already exists")


class DeviceNotFoundError(Exception):
    def __init__(self, device_id: str) -> None:
        self.device_id = device_id
        super().__init__(f"Device {device_id} not found")


class DeviceService:
    def __init__(self, repository: DeviceRepository) -> None:
        self._repository = repository

    def register(self, data: DeviceCreate) -> DeviceResponse:
        if self._repository.get_device(data.device_id) is not None:
            raise DeviceAlreadyExistsError(data.device_id)
        device = self._repository.add_device(data)
        logger.info("device_registered", device_id=safe_device_id(device.device_id), transaction_state="staged")
        return device

    def list(
        self,
        status: DeviceStatus | None = None,
        device_type: DeviceType | None = None,
        search: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[DeviceResponse]:
        devices = self._repository.list_devices()
        if status is not None:
            devices = [device for device in devices if device.status == status]
        if device_type is not None:
            devices = [device for device in devices if device.device_type == device_type]
        if search:
            term = search.casefold()
            devices = [
                device for device in devices
                if any(term in value.casefold() for value in (device.device_id, device.name, str(device.ip_address)))
            ]
        devices.sort(key=lambda device: device.device_id)
        start = offset or 0
        page_size = limit if limit is not None else DEFAULT_PAGE_SIZE if offset is not None else None
        return devices[start:start + page_size] if page_size is not None else devices[start:]

    def get_device_summary(self) -> DeviceSummary:
        devices = self._repository.list_devices()
        status_counts = {"online": 0, "offline": 0}
        device_types: set[str] = set()
        for device in devices:
            status_counts[device.status] += 1
            device_types.add(device.device_type)
        return DeviceSummary(
            total_devices=len(devices),
            online_count=status_counts["online"],
            offline_count=status_counts["offline"],
            device_types=sorted(device_types),
        )

    def get(self, device_id: str) -> DeviceResponse:
        device = self._repository.get_device(device_id)
        if device is None:
            raise DeviceNotFoundError(device_id)
        return device

    def update_status(self, device_id: str, status: DeviceStatus) -> DeviceResponse:
        device = self.get(device_id)
        updated = self._repository.update_status(device_id, status)
        if updated is None:
            raise DeviceNotFoundError(device_id)
        if device.status != updated.status:
            logger.info("device_status_changed", device_id=safe_device_id(device_id), transaction_state="staged")
        if device.status == "online" and updated.status == "offline":
            events.create_offline_alert(self._repository, device_id)
            logger.info("offline_alert_created", device_id=safe_device_id(device_id), transaction_state="staged")
        return updated

    def list_alerts(self) -> list[AlertResponse]:
        return self._repository.list_alerts()