import sqlite3

import pytest
from sqlalchemy import create_engine

from app.db.migrations import initialize_database


def test_legacy_user_migration_preserves_data_and_enforces_roles(tmp_path):
    database_path = tmp_path / "legacy.db"
    with sqlite3.connect(database_path) as connection:
        connection.execute("CREATE TABLE users (username VARCHAR(64) PRIMARY KEY NOT NULL, password_hash VARCHAR NOT NULL, role VARCHAR(16) NOT NULL)")
        connection.execute("INSERT INTO users VALUES ('existing', 'existing-hash', 'viewer')")
        connection.execute("CREATE TABLE devices (device_id VARCHAR PRIMARY KEY, name VARCHAR, device_type VARCHAR, ip_address VARCHAR, status VARCHAR)")
        connection.execute("INSERT INTO devices VALUES ('device-1', 'Existing', 'router', '192.0.2.1', 'online')")
        connection.execute("CREATE TABLE alerts (id INTEGER PRIMARY KEY, device_id VARCHAR NOT NULL, message VARCHAR NOT NULL, timestamp DATETIME NOT NULL)")
        connection.execute("INSERT INTO alerts VALUES (1, 'device-1', 'Existing alert', '2025-01-01 00:00:00')")

    engine = create_engine(f"sqlite:///{database_path}")
    initialize_database(engine)
    initialize_database(engine)
    with sqlite3.connect(database_path) as connection:
        row = connection.execute("SELECT username, password_hash, role, is_active, created_at FROM users").fetchone()
        assert row[:4] == ("existing", "existing-hash", "viewer", 1)
        assert row[4] is not None
        assert connection.execute("SELECT device_id, name FROM devices").fetchall() == [("device-1", "Existing")]
        assert connection.execute("SELECT id, device_id, message FROM alerts").fetchall() == [(1, "device-1", "Existing alert")]
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO users (username, password_hash, role) VALUES ('bad', 'hash', 'owner')")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE users SET role = 'owner' WHERE username = 'existing'")
        connection.execute("INSERT INTO users (username, password_hash, role) VALUES ('new', 'hash', 'admin')")
        active, created = connection.execute("SELECT is_active, created_at FROM users WHERE username = 'new'").fetchone()
        assert active == 1 and created is not None
    engine.dispose()


def test_migration_with_invalid_legacy_roles_rolls_back(tmp_path):
    database_path = tmp_path / "invalid.db"
    with sqlite3.connect(database_path) as connection:
        connection.execute("CREATE TABLE users (username VARCHAR(64) PRIMARY KEY NOT NULL, password_hash VARCHAR NOT NULL, role VARCHAR(16) NOT NULL)")
        connection.execute("INSERT INTO users VALUES ('existing', 'existing-hash', 'owner')")
    engine = create_engine(f"sqlite:///{database_path}")
    with pytest.raises(RuntimeError, match="invalid roles"):
        initialize_database(engine)
    with sqlite3.connect(database_path) as connection:
        assert connection.execute("SELECT * FROM users").fetchall() == [("existing", "existing-hash", "owner")]
        assert [row[1] for row in connection.execute("PRAGMA table_info(users)")] == ["username", "password_hash", "role"]
        assert connection.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='devices'").fetchone()[0] == 0
    engine.dispose()