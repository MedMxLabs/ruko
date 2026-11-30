"""Hit every endpoint of a RUNNING Ruko server with the real demo audio.  Usage:
    python scripts/e2e_live.py [http://127.0.0.1:8000]
Prints a JSON report and exits non-zero if any expectation fails."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
S = Path(__file__).resolve().parents[1] / "frontend" / "samples"
c = httpx.Client(base_url=BASE, timeout=300)
report, failures = {}, []


def check(name, cond, info=None):
    print(("PASS " if cond else "FAIL ") + name + (f"  {info}" if info is not None else ""))
    if not cond:
        failures.append(name)


def upload(path, name="audio"):
    return {name: (path.name, path.read_bytes(), "audio/ogg")}


h = c.get("/api/health").json()
check("GET /api/health", h["ok"] and h["payment_hold"] == "SIMULATED", h["models"])
c.post("/api/reset")
check("POST /api/consent", c.post("/api/consent", json={"agree": True}).json()["consented"])
check("POST /api/setup (language)", c.post("/api/setup", json={"language": "hi"}).status_code == 200)
p = c.post("/api/setup/parse", files=upload(S / "elder_contact.ogg")).json()
check("POST /api/setup/parse (spoken name+number)", p["ok"] and p["phone"] == "9876543210", p["heard"])
report["contact_readback"] = p["speech"]["text"]
s = c.post("/api/setup", json={"contact_name": p["name"], "contact_phone": p["phone"], "contact_upi": "rahul@okaxis"}).json()
check("POST /api/setup (save contact)", s["profile"]["contact_phone"] == "9876543210")
check("GET /api/profile", c.get("/api/profile").json()["setup_done"])
check("GET /api/samples", len(c.get("/api/samples").json()) == 4)

# 1) cloned emergency -> HELD/verifying -> family 'not me' -> CANCELLED
t = time.time()
r = c.post("/api/analyze", files=upload(S / "clone_20000.ogg")).json()
ck = r["check"]
report["clone"] = {k: ck[k] for k in ("transcript", "language", "asr_conf", "clone", "clone_method", "scam", "new_payee", "risk", "level", "amount", "upi_id", "reasons")} | {"seconds": round(time.time() - t, 1), "speech": r["speech"]["text"], "state_after_analyze": r["payment"]["state"]}
check("clone note -> high risk", ck["level"] == "high" and ck["risk"] > 0.6, ck["risk"])
check("clone note -> payment held + verifying", r["payment"]["state"] == "verifying" and r["payment"]["history"][0]["to"] == "held")
alerts = c.get("/api/dashboard").json()["alerts"]
check("simulated callback + family alert created", {"callback", "family_alert"} <= {a["kind"] for a in alerts})
pid = r["payment"]["id"]
v = c.post("/api/verify", json={"payment_id": pid, "verdict": "not_me"}).json()
check("family 'Maine nahi bheja' -> CANCELLED", v["payment"]["state"] == "cancelled", v["speech"]["text"])
report["clone"]["final_state"] = v["payment"]["state"]
report["clone"]["final_speech"] = v["speech"]["text"]
check("GET /api/payments/{id}", c.get(f"/api/payments/{pid}").json()["payment"]["state"] == "cancelled")
check("GET /api/tts (server TTS or 204 -> browser speech)", c.get("/api/tts", params={"text": v["speech"]["text"], "lang": "hi"}).status_code in (200, 204))

# 2) genuine -> low risk -> spoken 'haan' -> RELEASED
t = time.time()
r = c.post("/api/analyze", files=upload(S / "genuine_500.ogg")).json()
ck = r["check"]
report["genuine"] = {k: ck[k] for k in ("transcript", "language", "asr_conf", "clone", "clone_method", "scam", "new_payee", "risk", "level", "amount", "upi_id", "reasons")} | {"seconds": round(time.time() - t, 1), "speech": r["speech"]["text"], "state_after_analyze": r["payment"]["state"]}
check("genuine note -> low risk, asks elder with read-back", ck["level"] == "low" and r["next"] == "await_reply" and "पाँच सौ" in r["speech"]["text"], ck["risk"])
y = c.post("/api/voice-reply", data={"payment_id": r["payment"]["id"]}, files=upload(S / "elder_haan.ogg")).json()
check("POST /api/voice-reply (spoken 'haan, bhej do') -> RELEASED", y["payment"]["state"] == "released", y["heard"])
report["genuine"] |= {"elder_heard": y["heard"], "final_state": y["payment"]["state"], "final_speech": y["speech"]["text"]}

# 3) genuine again -> spoken 'nahi, ruko' -> CANCELLED (stop word)
r = c.post("/api/analyze", files=upload(S / "genuine_500.ogg")).json()
n = c.post("/api/voice-reply", data={"payment_id": r["payment"]["id"]}, files=upload(S / "elder_nahi.ogg")).json()
check("spoken 'nahi, ruko' -> CANCELLED", n["payment"]["state"] == "cancelled" and n["parsed"]["stop"], n["heard"])

# 4) timeout keeps money held
r = c.post("/api/analyze", files=upload(S / "genuine_500.ogg")).json()
to = c.post(f"/api/payments/{r['payment']['id']}/timeout").json()
check("15s timeout -> stays HELD", to["payment"]["state"] == "held")
to2 = c.post("/api/voice-reply", data={"payment_id": r["payment"]["id"], "text": "umm"}).json()
check("2nd unclear reply -> big tick/cross buttons", to2["show_buttons"] and to2["payment"]["state"] == "held")
check("POST /api/stop ('Ruko') cancels open payments", r["payment"]["id"] in c.post("/api/stop").json()["stopped"])

# 5) noisy unclear note
r1 = c.post("/api/analyze", files=upload(S / "noisy_unclear.ogg")).json()
r2 = c.post("/api/analyze", files=upload(S / "noisy_unclear.ogg")).json()
report["noisy"] = {"asr_conf": r1["check"]["asr_conf"], "transcript": r1["check"]["transcript"][:80], "speech_1": r1["speech"]["text"], "next_1": r1["next"], "next_2": r2["next"], "speech_2": r2["speech"]["text"]}
check("noisy note -> 'Awaaz saaf nahi aayi, dobara boliye'", r1["status"] == "unclear" and r1["next"] == "retry")
check("noisy note twice -> big tick/cross", r2["next"] == "buttons_note")
e = c.post("/api/escalate", json={"check_id": r2["check"]["id"], "ask_family": True}).json()
check("POST /api/escalate (green = ask family)", e["ui"]["color"] == "yellow")

# 5b) digital-arrest scam clip -> HIGH, amount + hold, never "surakshit"
t = time.time()
r = c.post("/api/analyze", files=upload(S / "digital_arrest_1lakh.ogg")).json()
ck = r["check"]
report["digital_arrest"] = {k: ck[k] for k in ("transcript", "language", "asr_conf", "clone", "clone_confident", "scam", "new_payee", "risk", "level", "amount", "upi_id", "signals", "reasons")} | {"seconds": round(time.time() - t, 1), "speech": r["speech"]["text"], "state_after_analyze": r["payment"] and r["payment"]["state"]}
check("digital arrest clip -> HIGH, hold, amount found", ck["level"] == "high" and ck["amount"] == 100000 and r["payment"]["state"] == "verifying", ck["risk"])
check("digital arrest clip never says 'आप सुरक्षित हैं'", "आप सुरक्षित हैं" not in r["speech"]["text"] and r["ui"]["color"] == "red")
vv = c.post("/api/verify", json={"payment_id": r["payment"]["id"], "verdict": "not_me"}).json()
check("digital arrest: family 'not me' -> CANCELLED", vv["payment"]["state"] == "cancelled")
report["digital_arrest"]["final_state"] = vv["payment"]["state"]

# 6) wallet endpoint guard + intent endpoint
pc = c.post("/api/payment", json={"action": "create", "amount": 999, "payee": "Test"}).json()
check("POST /api/payment create", pc["payment"]["state"] == "pending" and pc["simulated"])
check("POST /api/payment release without elder yes -> 409", c.post("/api/payment", json={"action": "release", "payment_id": pc["payment"]["id"]}).status_code == 409)
check("POST /api/intent (Tamil aamaam)", c.post("/api/intent", data={"text": "aamaam"}).json()["intent"] == "yes")
d = c.get("/api/dashboard").json()
report["dashboard_stats"] = d["stats"]
check("GET /api/dashboard", d["stats"]["checks"] >= 7 and d["stats"]["money_saved"] >= 20000, d["stats"])
check("frontend pages served", c.get("/").status_code == 200 and c.get("/family").status_code == 200)

print(json.dumps(report, ensure_ascii=False, indent=2))
print(f"\n{len(failures)} failures" if failures else "\nALL LIVE CHECKS PASSED")
sys.exit(1 if failures else 0)
