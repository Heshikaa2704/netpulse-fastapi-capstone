import os
from getpass import getpass

from sqlalchemy.orm import Session

from app.db.database import SessionLocal, engine
from app.db.migrations import initialize_database
from app.db.models import UserRow
from app.security import password_hasher


def create_missing_users(session: Session, password_prompt=getpass) -> list[str]:
    created = []
    for username, role in (("admin", "admin"), ("viewer", "viewer")):
        if session.get(UserRow, username) is not None:
            print(f"{username}: already exists; unchanged")
            continue
        configured_password = os.environ.get(f"NETPULSE_DEMO_{role.upper()}_PASSWORD") or None
        password = configured_password if configured_password is not None else password_prompt(f"New {username} password (minimum 12 characters): ")
        confirmation = password if configured_password is not None else password_prompt(f"Confirm {username} password: ")
        if len(password) < 12 or len(password) > 1024 or password != confirmation:
            raise ValueError("Passwords must match and contain 12 to 1024 characters")
        session.add(UserRow(username=username, password_hash=password_hasher.hash(password), role=role))
        created.append(username)
    return created


def main() -> None:
    initialize_database(engine)
    try:
        with SessionLocal.begin() as session:
            created = create_missing_users(session)
    except ValueError as error:
        raise SystemExit(str(error)) from error
    print(f"Created {len(created)} account(s); existing accounts and device data were unchanged.")


if __name__ == "__main__":
    main()