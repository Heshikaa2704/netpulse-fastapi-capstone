from sqlalchemy.engine import Engine

from app.db.models import Base


def initialize_database(engine: Engine) -> None:
    if engine.dialect.name != "sqlite":
        raise RuntimeError("NetPulse database initialization requires SQLite")

    with engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        Base.metadata.create_all(bind=connection)
        invalid_roles = connection.exec_driver_sql(
            "SELECT COUNT(*) FROM users WHERE role IS NULL OR role NOT IN ('admin', 'viewer')"
        ).scalar_one()
        if invalid_roles:
            raise RuntimeError("Cannot migrate users: invalid roles exist; correct them before starting NetPulse")

        columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(users)")}
        if "is_active" not in columns:
            connection.exec_driver_sql("ALTER TABLE users ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 1")
        if "created_at" not in columns:
            connection.exec_driver_sql("ALTER TABLE users ADD COLUMN created_at DATETIME")
        connection.exec_driver_sql("UPDATE users SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL")
        connection.exec_driver_sql(
            "CREATE TRIGGER IF NOT EXISTS users_validate_role_insert BEFORE INSERT ON users "
            "WHEN NEW.role IS NULL OR NEW.role NOT IN ('admin', 'viewer') "
            "BEGIN SELECT RAISE(ABORT, 'invalid user role'); END"
        )
        connection.exec_driver_sql(
            "CREATE TRIGGER IF NOT EXISTS users_validate_role_update BEFORE UPDATE OF role ON users "
            "WHEN NEW.role IS NULL OR NEW.role NOT IN ('admin', 'viewer') "
            "BEGIN SELECT RAISE(ABORT, 'invalid user role'); END"
        )
        connection.exec_driver_sql(
            "CREATE TRIGGER IF NOT EXISTS users_default_created_at AFTER INSERT ON users "
            "WHEN NEW.created_at IS NULL BEGIN UPDATE users SET created_at = CURRENT_TIMESTAMP "
            "WHERE username = NEW.username; END"
        )
        for index in Base.metadata.tables["alerts"].indexes:
            index.create(bind=connection, checkfirst=True)