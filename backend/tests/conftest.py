import os
import sys
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
BACKEND_DIR = TEST_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))
os.environ["DATABASE_URL"] = f"sqlite:///{(TEST_DIR / 'test_ai_insight.db').as_posix()}"

import pytest
from fastapi.testclient import TestClient

from app.database import engine
from app.main import app
from app.seed import reset_and_seed


@pytest.fixture(scope="session", autouse=True)
def seeded_database():
    reset_and_seed()
    yield
    engine.dispose()
    database_path = TEST_DIR / "test_ai_insight.db"
    if database_path.exists():
        database_path.unlink()


@pytest.fixture()
def client():
    return TestClient(app)
