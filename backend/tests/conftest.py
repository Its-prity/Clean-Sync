"""Shared Pytest fixtures providing an isolated SQLite database and upload directory."""

from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

# Ensure backend/ is importable regardless of where pytest is invoked from
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings, get_settings
from app.database.base import Base
from app.database.session import get_db
from app.main import app


@pytest.fixture()
def test_env(tmp_path: Path):
    """Create isolated SQLite DB, upload dir, Settings, and TestClient for each test."""
    db_file = tmp_path / "test_cleansync.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    test_settings = Settings(
        APP_NAME="CleanSync-Test",
        APP_ENV="testing",
        DEBUG=True,
        DATABASE_URL=f"sqlite:///{db_file.as_posix()}",
        UPLOAD_DIR=str(upload_dir),
        MAX_UPLOAD_SIZE_MB=1,
        MAX_PREVIEW_ROWS=20,
    )

    engine = create_engine(
        test_settings.DATABASE_URL,
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    def override_get_settings():
        return test_settings

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = override_get_settings

    with TestClient(app) as client:
        yield {
            "client": client,
            "session_factory": TestingSessionLocal,
            "settings": test_settings,
            "upload_dir": upload_dir,
        }

    app.dependency_overrides.clear()
    engine.dispose()

