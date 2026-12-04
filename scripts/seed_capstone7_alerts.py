import argparse

from sqlalchemy import select

from app.db.database import SessionLocal
from app.db.models import AlertRow
from app.services.demo_alerts import DEMO_ALERTS, remove_capstone7_alerts, seed_capstone7_alerts


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed or remove only the marked Capstone Hands-on 7 demo alerts.")
    parser.add_argument("--cleanup", action="store_true", help="Remove only this script's exact demo alert rows.")
    args = parser.parse_args()

    with SessionLocal.begin() as session:
        if args.cleanup:
            removed = remove_capstone7_alerts(session)
            print(f"Removed {removed} Capstone H7 demo alert(s). Device rows and other alerts were unchanged.")
            return
        created = seed_capstone7_alerts(session)

    with SessionLocal() as session:
        alerts = session.scalars(
            select(AlertRow)
            .where(AlertRow.message.in_([message for _, message in DEMO_ALERTS]))
            .order_by(AlertRow.id)
        ).all()
        print(f"Created {len(created)} demo alert(s); {len(DEMO_ALERTS) - len(created)} already existed.")
        for alert in alerts:
            print(f"id={alert.id} device_id={alert.device_id} message={alert.message}")


if __name__ == "__main__":
    main()