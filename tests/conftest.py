import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import database, models


os.environ["NETPULSE_CORS_ORIGINS"] = "http://127.0.0.1:5173,http://localhost:5173"


@pytest.fixture(autouse=True)
def session_factory(tmp_path, monkeypatch):
    monkeypatch.delenv("NETPULSE_DEMO_ADMIN_PASSWORD", raising=False)
    monkeypatch.delenv("NETPULSE_DEMO_VIEWER_PASSWORD", raising=False)
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}",
        connect_args={"check_same_thread": False},
    )
    models.Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", factory)
    monkeypatch.setattr("app.main.engine", engine)
    yield factory
    engine.dispose()


@pytest.fixture
def authenticated_admin(monkeypatch):
    from app.main import app
    from app.security import get_current_user

    admin = models.UserRow(username="test-admin", password_hash="unused", role="admin")
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: admin)