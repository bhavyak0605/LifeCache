"""Pytest fixtures providing isolated database and storage directories."""

from pathlib import Path
import sys
import tempfile

import pytest
from fastapi.testclient import TestClient

# Ensure backend/ is importable
BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


@pytest.fixture()
def test_client(monkeypatch, tmp_path):
    """Create a FastAPI TestClient backed by an isolated SQLite DB and upload dir."""
    db_file = tmp_path / "test_lifecache.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("USE_SUPABASE", "false")
    monkeypatch.setenv("LOCAL_DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("LOCAL_UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("ENABLE_AI_MODELS", "false")
    monkeypatch.setenv("REQUIRE_AUTH", "false")

    from app.config import get_settings
    from app.database import session as db_session

    get_settings.cache_clear()

    # Rebuild engine bound to temp SQLite file
    db_session.engine.dispose()
    db_session.engine = db_session._build_engine()
    db_session.SessionLocal.configure(bind=db_session.engine)
    db_session.init_db()

    from app.main import create_app

    app = create_app()
    with TestClient(app) as client:
        yield client

    db_session.engine.dispose()
    get_settings.cache_clear()
