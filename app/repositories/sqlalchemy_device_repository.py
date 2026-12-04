from datetime import timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AlertRow, DeviceRow
from app.models import AlertResponse, DeviceCreate, DeviceResponse, DeviceStatus


class SQLAlchemyDeviceRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_device(self, data: DeviceCreate) -> DeviceResponse:
        device = DeviceRow(
            device_id=data.device_id,
            name=data.name,
            device_type=data.device_type,
            ip_address=str(data.ip_address),
            status=data.status,
        )
        self._session.add(device)
        return self._device_response(device)

    def list_devices(self) -> list[DeviceResponse]:
        devices = self._session.scalars(select(DeviceRow)).all()
        return [self._device_response(device) for device in devices]

    def get_device(self, device_id: str) -> DeviceResponse | None:
        device = self._session.scalar(select(DeviceRow).where(DeviceRow.device_id == device_id))
        return self._device_response(device) if device is not None else None

    def update_status(self, device_id: str, status: DeviceStatus) -> DeviceResponse | None:
        device = self._session.scalar(select(DeviceRow).where(DeviceRow.device_id == device_id))
        if device is None:
            return None
        device.status = status
        return self._device_response(device)

    def save_alert(self, alert: AlertResponse) -> AlertResponse:
        timestamp = alert.timestamp
        if timestamp.tzinfo is not None:
            timestamp = timestamp.astimezone(timezone.utc)
        self._session.add(AlertRow(device_id=alert.device_id, message=alert.message, timestamp=timestamp))
        return alert.model_copy(deep=True)

    def list_alerts(self) -> list[AlertResponse]:
        alerts = self._session.scalars(select(AlertRow).order_by(AlertRow.id)).all()
        return [
            AlertResponse(
                device_id=alert.device_id,
                message=alert.message,
                timestamp=alert.timestamp.replace(tzinfo=timezone.utc)
                if alert.timestamp.tzinfo is None else alert.timestamp,
            )
            for alert in alerts
        ]

    @staticmethod
    def _device_response(device: DeviceRow) -> DeviceResponse:
        return DeviceResponse(
            device_id=device.device_id,
            name=device.name,
            device_type=device.device_type,
            ip_address=device.ip_address,
            status=device.status,
        )