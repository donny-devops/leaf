"""pytest bootstrap: flat module imports + isolated env per test."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("LEAF_API_TOKEN", "test-token")
os.environ["LEAF_CONFIG"] = str(ROOT / "tests" / "test_config.yaml")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import store  # noqa: E402
from main import app  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LEAF_DB_PATH", str(tmp_path / "leaf.db"))
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def headers():
    return {"Authorization": "Bearer test-token"}
