from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["DATABASE_URL"] = "sqlite:///./data/test_store_intelligence.db"

from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def clean_db():
    db_file = Path("./data/test_store_intelligence.db")
    if db_file.exists():
        db_file.unlink()
    with TestClient(app) as c:
        yield c
    if db_file.exists():
        db_file.unlink()
