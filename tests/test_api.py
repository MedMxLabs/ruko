"""API tests using the text path (no audio models needed)."""
CLONE = "Dadi main Rahul, accident ho gaya, police station mein hoon. Turant 20,000 rupaye naye UPI pe bhej do rahul.help@ybl, kisi ko mat batana"
GENUINE = "दादी, मैं राहुल बोल रहा हूँ। कल किताबों के लिए पाँच सौ रुपये चाहिए। मेरे वाले यूपीआई पर ही भेज देना, कोई जल्दी नहीं है।"


def test_health_and_static(client):
    h = client.get("/api/health").json()
    assert h["ok"] and h["payment_hold"] == "SIMULATED" and h["llm"] == "rules only"
    assert h["keys"]["GROQ_API_KEY"] == "key not set"
    assert h["keys"]["SARVAM_API_KEY"] == "key not set"
    assert "Ruko" in client.get("/").text
    assert "Family" in client.get("/family").text
    assert client.get("/app.js").status_code == 200
    assert len(client.get("/api/samples").json()) == 4


def test_consent_required(fresh_db):
    from fastapi.testclient import TestClient

    from ruko.main import app

    with TestClient(app) as c:
        c.post("/api/consent", json={"agree": False})
        assert c.post("/api/analyze", data={"transcript": "hello"}).status_code == 403
        assert c.post("/api/consent", json={"text": "haanji"}).json()["consented"] is True
        assert c.post("/api/analyze", data={"transcript": "hello"}).status_code == 200


def test_setup_parse_and_save(client):
    r = client.post("/api/setup/parse", data={"text": "Rahul, nau aath saat chhe paanch chaar teen do ek zero"}).json()
    assert r["ok"] and r["name"] == "Rahul" and r["phone"] == "9876543210"
    assert "नौ, आठ, सात" in r["speech"]["text"] and "सही है" in r["speech"]["text"]
    bad = client.post("/api/setup/parse", data={"text": "umm"}).json()
    assert not bad["ok"]
    assert client.post("/api/setup", json={"contact_phone": "123"}).status_code == 400


def test_clone_text_flow_held_then_family_not_me_cancels(client):
    r = client.post("/api/analyze", data={"transcript": CLONE}).json()
    # text-only path has no audio -> clone score is unknown (0.5, not confident)
    c = r["check"]
    assert c["scam"] >= 0.75 and c["new_payee"] == 1.0 and c["level"] == "high"
    assert r["payment"]["state"] == "verifying" and r["next"] == "await_family"
    assert "रुको" in r["speech"]["text"] and "बीस हज़ार रुपये" in r["speech"]["text"]
    pid = r["payment"]["id"]
    d = client.get("/api/dashboard").json()
    kinds = {a["kind"] for a in d["alerts"]}
    assert {"callback", "family_alert"} <= kinds and d["stats"]["held_or_verifying"] == 1
    # the elder saying yes is NOT enough while family has not confirmed
    y = client.post("/api/voice-reply", data={"payment_id": pid, "text": "haan bhejo"}).json()
    assert y["outcome"] == "waiting_family" and y["payment"]["state"] == "verifying"
    v = client.post("/api/verify", json={"payment_id": pid, "verdict": "not_me"}).json()
    assert v["payment"]["state"] == "cancelled" and "पैसा नहीं गया" in v["speech"]["text"]
    assert client.get(f"/api/payments/{pid}").json()["payment"]["last_message"]["text"] == v["speech"]["text"]
    assert client.get("/api/dashboard").json()["stats"]["money_saved"] == 20000


def test_family_me_then_elder_yes_releases(client):
    r = client.post("/api/analyze", data={"transcript": CLONE}).json()
    pid = r["payment"]["id"]
    v = client.post("/api/verify", json={"payment_id": pid, "verdict": "me"}).json()
    assert v["payment"]["state"] == "verifying" and "भेजना है" in v["speech"]["text"]
    y = client.post("/api/voice-reply", data={"payment_id": pid, "text": "हाँ जी"}).json()
    assert y["payment"]["state"] == "released"
    assert client.post("/api/verify", json={"payment_id": pid, "verdict": "not_me"}).status_code == 409


def test_genuine_text_flow_readback_and_release(client):
    r = client.post("/api/analyze", data={"transcript": GENUINE}).json()
    assert r["check"]["amount"] == 500 and r["check"]["new_payee"] == 0.0
    assert r["next"] == "await_reply" and r["payment"]["state"] == "pending"
    assert "पाँच सौ रुपये" in r["speech"]["text"]  # amount is read back before acting
    pid = r["payment"]["id"]
    u = client.post("/api/voice-reply", data={"payment_id": pid, "text": "hmm"}).json()
    assert u["outcome"] == "unclear" and u["payment"]["state"] == "held" and not u["show_buttons"]
    u2 = client.post(f"/api/payments/{pid}/timeout").json()
    assert u2["payment"]["state"] == "held" and u2["show_buttons"]  # 2 failures -> big tick/cross
    b = client.post("/api/voice-reply", data={"payment_id": pid, "text": "haan", "via": "button"}).json()
    assert b["payment"]["state"] == "released"


def test_stop_cancels_everything(client):
    p1 = client.post("/api/analyze", data={"transcript": CLONE}).json()["payment"]["id"]
    p2 = client.post("/api/analyze", data={"transcript": GENUINE}).json()["payment"]["id"]
    s = client.post("/api/voice-reply", data={"payment_id": p2, "text": "Ruko!"}).json()
    assert s["outcome"] == "stopped"
    for pid in (p1, p2):
        assert client.get(f"/api/payments/{pid}").json()["payment"]["state"] == "cancelled"
    assert client.post("/api/stop").json()["stopped"] == []


def test_payment_endpoint_guards(client):
    c = client.post("/api/payment", json={"action": "create", "amount": 999, "payee": "X"}).json()
    pid = c["payment"]["id"]
    assert c["simulated"] is True and c["payment"]["state"] == "pending"
    assert client.post("/api/payment", json={"action": "release", "payment_id": pid}).status_code == 409
    assert client.post("/api/payment", json={"action": "hold", "payment_id": pid}).json()["payment"]["state"] == "held"
    assert client.post("/api/payment", json={"action": "cancel", "payment_id": pid}).json()["payment"]["state"] == "cancelled"
    assert client.post("/api/payment", json={"action": "fly", "payment_id": pid}).status_code == 400
    assert client.post("/api/verify", json={"payment_id": "nope", "verdict": "me"}).status_code == 404


def test_no_money_message(client):
    r = client.post("/api/analyze", data={"transcript": "Mummy shaam ko call karna, khana kha liya?"}).json()
    assert r["next"] == "done" and r["payment"] is None and r["ui"]["color"] == "green"


def test_intent_endpoint(client):
    assert client.post("/api/intent", data={"text": "aamaam"}).json()["intent"] == "yes"
    assert client.post("/api/intent", data={"text": "vendaam"}).json()["intent"] == "no"


def test_bad_audio_is_unclear_not_crash(client):
    r = client.post("/api/analyze", files={"audio": ("x.ogg", b"not really audio", "audio/ogg")}).json()
    assert r["status"] == "unclear" and r["payment"] is None
    r2 = client.post("/api/analyze", files={"audio": ("x.ogg", b"still not audio", "audio/ogg")}).json()
    assert r2["next"] == "buttons_note"
    e = client.post("/api/escalate", json={"check_id": r2["check"]["id"], "ask_family": True}).json()
    assert e["ui"]["color"] == "yellow"


def test_no_audio_stored(client):
    import sqlite3

    from ruko import config

    con = sqlite3.connect(config.settings.db_path)
    cols = [r[1] for r in con.execute("PRAGMA table_info(checks)")]
    assert not any("audio" in c and c != "audio_deleted" for c in cols)


NO_AMOUNT_SCAM = (
    "Dadi main Rahul, accident ho gaya, police station mein hoon. "
    "Turant naye UPI pe bhej do rahul.help@ybl, kisi ko mat batana"
)


def test_high_risk_no_amount_is_done_not_await_family(client):
    """No ghost payment row, and UI must not wait on family polling without a payment id."""
    r = client.post("/api/analyze", data={"transcript": NO_AMOUNT_SCAM}).json()
    assert r["check"]["action"] == "hold_and_verify" and r["check"]["amount"] is None
    assert r["payment"] is None and r["next"] == "done" and r["ui"]["state"] == "held"
    alerts = client.get("/api/dashboard").json()["alerts"]
    assert any(a["kind"] == "family_alert" and a["payment_id"] is None for a in alerts)


def test_stop_aborts_in_flight_analyze_before_hold_lands(client, monkeypatch):
    """If Stop bumps the epoch during analyze save, the hold is cancelled instead of surviving."""
    from ruko import db, pipeline

    real_save = db.save_payment

    def save_and_stop(p):
        pipeline._bump_stop_epoch()
        return real_save(p)

    monkeypatch.setattr(db, "save_payment", save_and_stop)
    r = client.post("/api/analyze", data={"transcript": CLONE}).json()
    assert r.get("aborted") is True and r["next"] == "done"
    assert r["ui"]["state"] == "cancelled"
    open_holds = [p for p in db.list_payments(open_only=True)]
    assert open_holds == []
