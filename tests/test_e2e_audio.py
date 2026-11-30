"""Full pipeline on the real (synthetic) demo audio with the real open-source models.
Slow on first run (downloads faster-whisper small + the wav2vec2 deepfake classifier). Skip with -m 'not slow'."""
from pathlib import Path

import pytest

SAMPLES = Path(__file__).resolve().parents[1] / "frontend" / "samples"
pytestmark = pytest.mark.slow


@pytest.fixture()
def real_client(fresh_db, monkeypatch):
    monkeypatch.setenv("RUKO_ASR", "whisper")
    from fastapi.testclient import TestClient

    from ruko import config
    from ruko.main import app

    config.reload_settings()
    with TestClient(app) as c:
        c.post("/api/consent", json={"agree": True})
        c.post("/api/setup", json={"language": "hi", "contact_name": "Rahul", "contact_phone": "9876543210",
                                   "contact_upi": "rahul@okaxis"})
        yield c


def _upload(c, name):
    return c.post("/api/analyze", files={"audio": (name, (SAMPLES / name).read_bytes(), "audio/ogg")}).json()


def test_clone_note_held_then_cancelled(real_client):
    r = _upload(real_client, "clone_20000.ogg")
    c = r["check"]
    print("clone:", {k: c[k] for k in ("transcript", "clone", "scam", "new_payee", "risk", "level", "amount")})
    assert c["level"] == "high" and c["risk"] > 0.6 and c["amount"] == 20000
    assert r["payment"]["state"] == "verifying"
    v = real_client.post("/api/verify", json={"payment_id": r["payment"]["id"], "verdict": "not_me"}).json()
    assert v["payment"]["state"] == "cancelled"


def test_genuine_note_then_spoken_haan_releases(real_client):
    r = _upload(real_client, "genuine_500.ogg")
    c = r["check"]
    print("genuine:", {k: c[k] for k in ("transcript", "clone", "scam", "new_payee", "risk", "level", "amount")})
    assert c["amount"] == 500 and c["risk"] <= 0.6 and r["next"] == "await_reply"
    reply = real_client.post("/api/voice-reply", data={"payment_id": r["payment"]["id"]},
                             files={"audio": ("haan.ogg", (SAMPLES / "elder_haan.ogg").read_bytes(), "audio/ogg")}).json()
    print("reply heard:", reply["heard"], reply["parsed"])
    assert reply["parsed"]["intent"] == "yes" and reply["payment"]["state"] == "released"


def test_spoken_nahi_cancels(real_client):
    r = _upload(real_client, "genuine_500.ogg")
    reply = real_client.post("/api/voice-reply", data={"payment_id": r["payment"]["id"]},
                             files={"audio": ("nahi.ogg", (SAMPLES / "elder_nahi.ogg").read_bytes(), "audio/ogg")}).json()
    assert reply["parsed"]["intent"] == "no" and reply["payment"]["state"] == "cancelled"


def test_noisy_note_asks_to_repeat_then_buttons(real_client):
    r1 = _upload(real_client, "noisy_unclear.ogg")
    assert r1["status"] == "unclear" and r1["next"] == "retry" and "दोबारा" in r1["speech"]["text"]
    r2 = _upload(real_client, "noisy_unclear.ogg")
    assert r2["next"] == "buttons_note"


def test_contact_by_voice(real_client):
    r = real_client.post("/api/setup/parse", files={"audio": ("c.ogg", (SAMPLES / "elder_contact.ogg").read_bytes(), "audio/ogg")}).json()
    print("contact heard:", r["heard"])
    assert r["ok"] and r["phone"] == "9876543210"


def test_digital_arrest_clip_is_high_never_safe(real_client):
    r = _upload(real_client, "digital_arrest_1lakh.ogg")
    c = r["check"]
    print("digital arrest:", {k: c[k] for k in ("transcript", "clone", "clone_confident", "scam", "new_payee", "risk", "level", "amount", "upi_id")})
    assert c["level"] == "high" and c["action"] == "hold_and_verify" and c["amount"] == 100000
    assert "आप सुरक्षित हैं" not in r["speech"]["text"] and r["ui"]["color"] == "red"
    assert r["payment"]["state"] == "verifying"
    v = real_client.post("/api/verify", json={"payment_id": r["payment"]["id"], "verdict": "not_me"}).json()
    assert v["payment"]["state"] == "cancelled"
