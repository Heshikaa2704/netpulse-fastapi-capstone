from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import AlertRow, DeviceRow
from app.main import app
from app.services.demo_alerts import DEMO_ALERTS, remove_capstone7_alerts, seed_capstone7_alerts


pytestmark = pytest.mark.usefixtures("authenticated_admin")


def _insert_device(session, device_id, name, device_type, status):
    session.add(
        DeviceRow(
            device_id=device_id,
            name=name,
            device_type=device_type,
            ip_address=f"192.0.2.{len(device_id)}",
            status=status,
        )
    )


def _insert_alert(session, device_id, message, timestamp):
    session.add(AlertRow(device_id=device_id, message=message, timestamp=timestamp))


def test_analytics_endpoint_returns_empty_groups_and_alerts():
    with TestClient(app) as client:
        response = client.get("/analytics/devices", headers={"X-Request-ID": "analytics-empty"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "analytics-empty"
    assert response.json() == {
        "device_totals": {"total_devices": 0, "online_count": 0, "offline_count": 0},
        "device_type_counts": [
            {"device_type": "router", "total": 0, "online": 0, "offline": 0},
            {"device_type": "switch", "total": 0, "online": 0, "offline": 0},
            {"device_type": "server", "total": 0, "online": 0, "offline": 0},
        ],
        "alert_totals": {"total_alerts": 0, "repeated_device_count": 0},
        "alert_counts_by_device": [],
        "repeated_alert_devices": [],
        "latest_alerts": [],
    }


def test_analytics_groups_counts_joins_and_selects_latest_alerts(session_factory):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with session_factory() as session:
        _insert_device(session, "RTR-103", "Core Router", "router", "online")
        _insert_device(session, "SWT-201", "Branch Switch", "switch", "offline")
        _insert_device(session, "SRV-301", "App Server", "server", "online")
        _insert_alert(session, "RTR-103", "DEMO alert one", now - timedelta(minutes=2))
        _insert_alert(session, "RTR-103", "DEMO alert two", now)
        _insert_alert(session, "SWT-201", "Single alert", now - timedelta(minutes=1))
        session.commit()

    with TestClient(app) as client:
        response = client.get("/analytics/devices")

    assert response.status_code == 200
    data = response.json()
    assert data["device_totals"] == {"total_devices": 3, "online_count": 2, "offline_count": 1}
    assert data["device_type_counts"] == [
        {"device_type": "router", "total": 1, "online": 1, "offline": 0},
        {"device_type": "switch", "total": 1, "online": 0, "offline": 1},
        {"device_type": "server", "total": 1, "online": 1, "offline": 0},
    ]
    assert data["alert_totals"] == {"total_alerts": 3, "repeated_device_count": 1}
    assert data["alert_counts_by_device"] == [
        {"device_id": "RTR-103", "device_name": "Core Router", "alert_count": 2},
        {"device_id": "SRV-301", "device_name": "App Server", "alert_count": 0},
        {"device_id": "SWT-201", "device_name": "Branch Switch", "alert_count": 1},
    ]
    assert data["repeated_alert_devices"] == [
        {"device_id": "RTR-103", "device_name": "Core Router", "alert_count": 2},
    ]
    assert [(alert["device_id"], alert["message"]) for alert in data["latest_alerts"]] == [
        ("RTR-103", "DEMO alert two"),
        ("SWT-201", "Single alert"),
    ]


def test_capstone7_alert_seed_is_idempotent_and_cleanup_preserves_other_alerts(session_factory):
    with session_factory() as session:
        for device_id in {device_id for device_id, _ in DEMO_ALERTS}:
            _insert_device(session, device_id, f"Device {device_id}", "router", "online")
        _insert_alert(session, "RTR-106", "Pre-existing alert", datetime.now(timezone.utc).replace(tzinfo=None))
        session.commit()

    with session_factory() as session:
        assert len(seed_capstone7_alerts(session)) == 4
        session.commit()
    with session_factory() as session:
        assert seed_capstone7_alerts(session) == []
        session.commit()
    with session_factory() as session:
        assert remove_capstone7_alerts(session) == 4
        session.commit()
        messages = set(session.scalars(select(AlertRow.message)).all())
    assert messages == {"Pre-existing alert"}