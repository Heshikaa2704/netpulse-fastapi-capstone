from datetime import timezone

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import AlertRow, DeviceRow
from app.models import DeviceAnalyticsResponse, DeviceAnalyticsTotals, DeviceAlertCount, DeviceTypeAnalytics, AlertAnalyticsTotals, LatestDeviceAlert


DEVICE_TYPES = ("router", "switch", "server")


class AnalyticsRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_device_analytics(self) -> DeviceAnalyticsResponse:
        totals = self._session.execute(
            select(
                func.count(DeviceRow.device_id),
                func.coalesce(func.sum(case((DeviceRow.status == "online", 1), else_=0)), 0),
                func.coalesce(func.sum(case((DeviceRow.status == "offline", 1), else_=0)), 0),
            )
        ).one()

        grouped_rows = self._session.execute(
            select(
                DeviceRow.device_type,
                func.count(DeviceRow.device_id),
                func.sum(case((DeviceRow.status == "online", 1), else_=0)),
                func.sum(case((DeviceRow.status == "offline", 1), else_=0)),
            )
            .where(
                and_(
                    DeviceRow.device_type.in_(DEVICE_TYPES),
                    or_(DeviceRow.status == "online", DeviceRow.status == "offline"),
                )
            )
            .group_by(DeviceRow.device_type)
        ).all()
        grouped = {
            row[0]: DeviceTypeAnalytics(device_type=row[0], total=row[1], online=row[2], offline=row[3])
            for row in grouped_rows
        }
        type_counts = [
            grouped.get(device_type, DeviceTypeAnalytics(device_type=device_type, total=0, online=0, offline=0))
            for device_type in DEVICE_TYPES
        ]

        per_device_query = (
            select(DeviceRow.device_id, DeviceRow.name, func.count(AlertRow.id).label("alert_count"))
            .select_from(DeviceRow)
            .outerjoin(AlertRow, AlertRow.device_id == DeviceRow.device_id)
            .group_by(DeviceRow.device_id, DeviceRow.name)
        )
        per_device_rows = self._session.execute(per_device_query.order_by(DeviceRow.device_id)).all()
        repeated_rows = self._session.execute(
            per_device_query.having(func.count(AlertRow.id) > 1).order_by(func.count(AlertRow.id).desc(), DeviceRow.device_id)
        ).all()

        latest_per_device = (
            select(
                AlertRow.id.label("id"),
                AlertRow.device_id.label("device_id"),
                AlertRow.message.label("message"),
                AlertRow.timestamp.label("timestamp"),
                func.row_number()
                .over(partition_by=AlertRow.device_id, order_by=(AlertRow.timestamp.desc(), AlertRow.id.desc()))
                .label("alert_rank"),
            )
            .subquery()
        )
        latest_rows = self._session.execute(
            select(
                latest_per_device.c.id,
                latest_per_device.c.device_id,
                DeviceRow.name,
                latest_per_device.c.message,
                latest_per_device.c.timestamp,
            )
            .join(DeviceRow, DeviceRow.device_id == latest_per_device.c.device_id)
            .where(latest_per_device.c.alert_rank == 1)
            .order_by(latest_per_device.c.timestamp.desc(), latest_per_device.c.id.desc())
            .limit(10)
        ).all()

        alert_count = self._session.scalar(select(func.count(AlertRow.id))) or 0
        device_alert_counts = [self._device_alert_count(row) for row in per_device_rows]
        repeated_alert_devices = [self._device_alert_count(row) for row in repeated_rows]
        latest_alerts = [
            LatestDeviceAlert(
                id=row[0],
                device_id=row[1],
                device_name=row[2],
                message=row[3],
                timestamp=row[4].replace(tzinfo=timezone.utc) if row[4].tzinfo is None else row[4],
            )
            for row in latest_rows
        ]
        return DeviceAnalyticsResponse(
            device_totals=DeviceAnalyticsTotals(total_devices=totals[0], online_count=totals[1], offline_count=totals[2]),
            device_type_counts=type_counts,
            alert_totals=AlertAnalyticsTotals(total_alerts=alert_count, repeated_device_count=len(repeated_alert_devices)),
            alert_counts_by_device=device_alert_counts,
            repeated_alert_devices=repeated_alert_devices,
            latest_alerts=latest_alerts,
        )

    @staticmethod
    def _device_alert_count(row) -> DeviceAlertCount:
        return DeviceAlertCount(device_id=row[0], device_name=row[1], alert_count=row[2])