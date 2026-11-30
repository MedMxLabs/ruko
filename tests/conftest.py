import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
_tmp = tempfile.mkdtemp(prefix="ruko_test_")
os.environ.setdefault("RUKO_DB", os.path.join(_tmp, "test.sqlite3"))
os.environ["RUKO_PRELOAD"] = "0"
os.environ["RUKO_TTS"] = "off"
for k in ("GROQ_API_KEY", "OLLAMA_URL", "SARVAM_API_KEY"):
    os.environ.pop(k, None)

from ruko import config, db  # noqa: E402

config.reload_settings()


@pytest.fixture()
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("RUKO_DB", str(tmp_path / "t.sqlite3"))
    config.reload_settings()
    db.conn()
    yield
    monkeypatch.setenv("RUKO_DB", os.environ.get("RUKO_DB", ""))


@pytest.fixture()
def client(fresh_db):
    from fastapi.testclient import TestClient

    from ruko.main import app

    with TestClient(app) as c:
        c.post("/api/consent", json={"agree": True})
        c.post("/api/setup", json={"language": "hi", "contact_name": "Rahul", "contact_phone": "9876543210",
                                   "contact_upi": "rahul@okaxis"})
        yield c
