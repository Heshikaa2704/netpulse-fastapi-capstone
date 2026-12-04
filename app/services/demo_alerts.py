from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import AlertRow, DeviceRow


DEMO_ALERTS = (
    ("RTR-106", "[DEMO H7] Packet loss threshold exceeded"),
    ("RTR-106", "[DEMO H7] Interface error rate elevated"),
    ("RTR-106", "[DEMO H7] Link latency threshold exceeded"),
    ("RTR-106", "[DEMO H7] Interface flapping detected"),
)


def seed_capstone7_alerts(session: Session) -> list[tuple[str, str]]:
    device_ids = {device_id for device_id, _ in DEMO_ALERTS}
    existing_devices = set(session.scalars(select(DeviceRow.device_id).where(DeviceRow.device_id.in_(device_ids))))
    missing_devices = device_ids - existing_devices
    if missing_devices:
        raise ValueError(f"Cannot seed demo alerts; missing devices: {', '.join(sorted(missing_devices))}")

    existing_alerts = set(
        session.execute(
            select(AlertRow.device_id, AlertRow.message).where(
                AlertRow.message.in_([message for _, message in DEMO_ALERTS])
            )
        ).all()
    )
    created = []
    timestamp = datetime.now(timezone.utc).replace(tzinfo=None)
    for offset, (device_id, message) in enumerate(DEMO_ALERTS):
        if (device_id, message) in existing_alerts:
            continue
        session.add(
            AlertRow(
                device_id=device_id,
                message=message,
                timestamp=timestamp - timedelta(seconds=len(DEMO_ALERTS) - offset),
            )
        )
        created.append((device_id, message))
    session.flush()
    return created


def remove_capstone7_alerts(session: Session) -> int:
    removed = 0
    for device_id, message in DEMO_ALERTS:
        result = session.execute(
            delete(AlertRow).where(AlertRow.device_id == device_id, AlertRow.message == message)
        )
        removed += result.rowcount or 0
    return removed