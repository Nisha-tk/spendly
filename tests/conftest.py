import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import database.db as db  # noqa: E402

# app.py creates and seeds the database on import, so redirect it first.
_import_dir = tempfile.TemporaryDirectory()
db.DB_PATH = Path(_import_dir.name) / "import.db"

from app import app as flask_app  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    """The Flask app on a fresh, seeded database for each test."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    db.seed_db()
    flask_app.config.update(TESTING=True)
    return flask_app


@pytest.fixture
def client(app):
    return app.test_client()
