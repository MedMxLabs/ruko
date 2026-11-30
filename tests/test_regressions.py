"""Regression tests for the bugs found in review (digital arrest LOW, ₹50 vs ₹50,000, UPI extraction,
clone-score wording, fuzzy known payee, codec-erratic clone model, 'surakshit' safety rule)."""
import numpy as np
import pytest

from ruko import pipeline, risk, spoof
from ruko.scam_intent import analyse_text, extract_upi, fuzzy_known_upi, new_payee_score, claimed_name

# What Whisper actually produced for an unseen digital-arrest clip (from the review)
DIGITAL_ARREST = ("नमस्ते, मैं CBI से इंस्पक्तर शर्मा बोल रहा हूँ. आपके आदार काएड़ पर मनी लोंडरिंका केस है, और आप आप ही "
                  "धिजितल अरेस्ट में है. किसी को भी मत बताये. वेरिफिकेशन के लिए एक लाक्रुपय, तुरन्त इस यूप्याई पर भेजिए, राजेश वर्मा, 8, YBL.")
SON_SCAM = "अभी तुरन्त पचास हाजार रुपय बहेज दो, राहुल हेल्प एट पेटीं, किसी को मत बताना"
CONTACTS = ["Rahul", "राहुल"]


# ---- (1) digital arrest ----------------------------------------------------------------------------------------
def test_digital_arrest_is_high_with_amount_and_upi_even_when_clone_score_is_low():
    r = analyse_text(DIGITAL_ARREST, CONTACTS, use_llm=False)
    assert r.amount == 100000 and r.upi_id == "rajesh.varma@ybl"
    assert {"authority", "money_ask", "urgency", "secrecy"} <= set(r.signals)
    np_score, _ = new_payee_score(r, ["rahul@okaxis"])
    for clone in (0.0, 0.167, 0.5, 1.0):  # whatever the (erratic) clone model says
        res = risk.assess(clone, r.scam_score, np_score, r.amount, clone_confident=False, signals=r.signals)
        assert res.level == "high" and res.action == "hold_and_verify", clone


@pytest.mark.parametrize("sig", [["authority", "money_ask", "urgency"], ["authority", "money_ask", "secrecy"]])
def test_authority_money_pressure_never_low(sig):
    res = risk.assess(0.0, 0.3, 0.0, 500, clone_confident=True, signals=sig)
    assert res.level in ("medium", "high") and res.override
    assert risk.assess(0.0, 0.3, 0.0, 50000, signals=sig).action == "hold_and_verify"


def test_strong_scam_with_money_never_low():
    res = risk.assess(0.0, 0.8, 0.0, 1000, signals=["money_ask", "urgency"])  # formula alone = 0.32 -> LOW
    assert res.risk < 0.4 and res.level == "medium"


# ---- (2) amounts -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", ["पचास हाजार रुपय भेज दो", "पचास हजार रुपये", "पचास हज़ार रुपये भेजो", "50,000 rupaye bhejo",
                                  "pachaas hazaar rupaye", "50 हजार रुपये"])
def test_fifty_thousand_not_fifty(text):
    assert analyse_text(text, use_llm=False).amount == 50000


def test_glued_lakh_and_no_false_amounts():
    assert analyse_text("एक लाक्रुपय तुरन्त भेजिए", use_llm=False).amount == 100000
    assert analyse_text("एक लाक्फ्रुपै भेजिए", use_llm=False).amount == 100000
    assert analyse_text("लाकर में रखा है", use_llm=False).amount is None  # prefix-only match must not invent ₹1,00,000


# ---- (3) UPI extraction ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("text,upi", [
    ("rahul help at the rate ybl", "rahul.help@ybl"),
    ("rahul dot help at ybl", "rahul.help@ybl"),
    ("राहुल.help at YBL किसी को मत बताना", "rahul.help@ybl"),
    ("send to rahul.help@ybl now", "rahul.help@ybl"),
    ("UPI ID है, राहुल हेल्प एट पेटीं", "rahul.help@paytm"),
    ("भेजिए Rajesh Verma 8 YBL", "rajesh.verma@ybl"),
    ("राहुल हेल्प एट वाईबीएल", "rahul.help@ybl"),
])
def test_upi_variants(text, upi):
    assert extract_upi(text) == upi


@pytest.mark.parametrize("text", ["meet at 5 pm", "ghar at home samosa", "dadi ek upi ID bhejo", "आज शाम 8 बजे आना"])
def test_no_false_upi(text):
    assert extract_upi(text) is None


def test_son_scam_full_extraction():
    r = analyse_text(SON_SCAM, CONTACTS, use_llm=False)
    assert r.amount == 50000 and r.upi_id == "rahul.help@paytm"


# ---- (4) wording depends on the clone score ---------------------------------------------------------------------
@pytest.fixture()
def hold_client(client, monkeypatch):
    """Run the audio pipeline on a real sample with scripted ASR + clone scores (fast, no models)."""
    from pathlib import Path

    from ruko import asr, audio

    data = (Path(__file__).resolve().parents[1] / "frontend" / "samples" / "elder_haan.ogg").read_bytes()
    # Fake PCM so these regressions don't need ffmpeg installed (they test risk/wording, not decode).
    fake = np.zeros(audio.SR * 2, dtype=np.float32)
    monkeypatch.setattr(audio, "decode_bytes", lambda data, denoise=False, max_seconds=120: fake)
    monkeypatch.setattr(audio, "quality", lambda a: audio.Quality(2.0, -20.0, 25.0, 0.0))

    def run(clone, confident, text=SON_SCAM):
        monkeypatch.setattr(asr, "transcribe", lambda a, hint=None, detect=True: asr.Transcript(
            text=text, language="hi", language_prob=1, confidence=0.9, engine="test"))
        monkeypatch.setattr(spoof, "score", lambda a, snr_db=None: spoof.SpoofResult(clone, confident, "test", ""))
        return client.post("/api/analyze", files={"audio": ("n.ogg", data, "audio/ogg")}).json()
    return run


def test_high_warning_blames_voice_only_when_clone_score_is_high(hold_client):
    hi = hold_client(0.95, True)
    assert hi["check"]["level"] == "high" and "आवाज़ नकली" in hi["speech"]["text"]
    lo = hold_client(0.167, True)
    assert lo["check"]["action"] == "hold_and_verify" and lo["payment"]["state"] == "verifying"  # held either way
    assert "आवाज़ नकली" not in lo["speech"]["text"] and "धोखा" in lo["speech"]["text"]
    unsure = hold_client(0.95, False)  # clone model says fake but is not confident (e.g. Opus) -> don't claim it
    assert "आवाज़ नकली" not in unsure["speech"]["text"] and "धोखा" in unsure["speech"]["text"]


def test_callback_goes_to_saved_contact_not_to_a_name_in_the_note(hold_client):
    r = hold_client(0.1, True, DIGITAL_ARREST)
    assert r["check"]["level"] == "high" and r["payment"]["amount"] == 100000
    assert "Rahul" in r["speech"]["text"] and "Cbi" not in r["speech"]["text"] and "CBI" not in r["speech"]["text"]
    assert r["payment"]["upi_id"] == "rajesh.varma@ybl"


# ---- never say "surakshit" unless it is safe ---------------------------------------------------------------------
SAFE = "आप सुरक्षित हैं"


def test_digital_arrest_never_says_surakshit(hold_client):
    for clone in (0.0, 0.167, 0.9):
        assert SAFE not in hold_client(clone, True, DIGITAL_ARREST)["speech"]["text"]


def test_suspicious_without_amount_warns_instead_of_reassuring(client):
    t = "मैं CBI से बोल रहा हूँ, आप डिजिटल अरेस्ट में हैं, किसी को मत बताइए, तुरंत वेरिफिकेशन कीजिए"
    r = client.post("/api/analyze", data={"transcript": t}).json()
    assert SAFE not in r["speech"]["text"] and r["ui"]["color"] != "green"
    assert any(a["kind"] == "family_alert" for a in client.get("/api/dashboard").json()["alerts"])


def test_safe_helper():
    ok = risk.assess(0.0, 0.0, 0.0, None)
    assert pipeline.safe_to_say_safe(ok, False, 0.0, 0.0)
    assert not pipeline.safe_to_say_safe(ok, True, 1.0, 0.0)          # money ask to a new payee
    assert not pipeline.safe_to_say_safe(ok, False, 0.0, 0.5)          # scammy text
    assert not pipeline.safe_to_say_safe(risk.assess(0.5, 0.5, 0.5, None), False, 0.0, 0.0)  # risk not low


def test_genuine_note_stays_low():
    r = analyse_text("दादी, मैं राहुल बोल रहा हूँ। किताबों के लिए पाँच सौ रुपये चाहिए। मेरे वाले यूपीआई पर ही भेज देना, कोई जल्दी नहीं है।", CONTACTS, use_llm=False)
    res = risk.assess(0.75, r.scam_score, new_payee_score(r, ["rahul@okaxis"])[0], r.amount, True, signals=r.signals)
    assert res.level == "low" and res.override is None and r.amount == 500


# ---- (6) fuzzy known payee --------------------------------------------------------------------------------------
def test_fuzzy_known_upi():
    known = {"rahul.sharma@ybl"}
    assert fuzzy_known_upi("rahur.sharma@ybl", known) == "rahul.sharma@ybl"
    assert fuzzy_known_upi("rahul.sharma@paytm", known) is None          # different handle = different account
    assert fuzzy_known_upi("rajesh.verma@ybl", known) is None
    assert fuzzy_known_upi("rahul.sharma@ybl", known) is None            # exact is handled separately


def test_asr_slip_is_not_treated_as_new_but_never_silently_trusted():
    r = analyse_text("दादी मैं राहुल, rahur.sharma@ybl पर पाँच सौ रुपये भेज दो", CONTACTS, use_llm=False)
    assert r.upi_id == "rahur.sharma@ybl"
    score, why = new_payee_score(r, ["rahul.sharma@ybl"])
    assert score == 0.3 and "very close" in why                      # not 1.0 (new) and not 0.0 (trusted)
    assert risk.assess(0.0, 0.0, score, 500, signals=r.signals, fuzzy_payee=True).level == "medium"  # look-alike guard
    assert new_payee_score(r, [])[0] == 1.0
    assert new_payee_score(analyse_text("rahul.sharma@ybl", use_llm=False), ["rahul.sharma@ybl"])[0] == 0.0


def test_fuzzy_contact_name():
    assert claimed_name("दादी मैं रहुल बोल रहा हूँ", CONTACTS) == "राहुल"
    assert claimed_name("main Rahur hoon", ["Rahul"]) == "Rahul"
    assert claimed_name("main Rakesh hoon", ["Rahul"]) == "Rakesh"        # a genuinely different name is not matched


# ---- (5) codec-erratic clone model ------------------------------------------------------------------------------
def _fake_audio():
    return np.zeros(16000 * 6, dtype=np.float32)


def test_clone_score_is_uncertain_when_codec_variants_disagree(monkeypatch):
    monkeypatch.setattr(spoof.config.settings, "spoof_engine", "hf")
    monkeypatch.setattr(spoof, "_load", lambda: object())
    vals = iter([0.0, 0.25, 0.75])                                   # same clip: mp3-like 0.0 vs Opus 0.75
    monkeypatch.setattr(spoof, "_model_score", lambda a: next(vals))
    monkeypatch.setattr(spoof, "_opus_roundtrip", lambda a, br: _fake_audio())
    res = spoof.score(_fake_audio(), snr_db=30)
    assert res.confident is False and "unreliable" in res.note and 0.3 < res.score < 0.4
    # an unsure clone check keeps the family callback mandatory for payments over ₹2,000, even for a polite note
    assert risk.assess(res.score, 0.1, 0.0, 5000, clone_confident=res.confident).action == "hold_and_verify"
    assert risk.assess(res.score, 0.1, 0.0, 500, clone_confident=res.confident).action == "confirm_with_elder"


def test_clone_score_confident_when_variants_agree(monkeypatch):
    monkeypatch.setattr(spoof.config.settings, "spoof_engine", "hf")
    monkeypatch.setattr(spoof, "_load", lambda: object())
    monkeypatch.setattr(spoof, "_model_score", lambda a: 0.98)
    monkeypatch.setattr(spoof, "_opus_roundtrip", lambda a, br: _fake_audio())
    res = spoof.score(_fake_audio(), snr_db=30)
    assert res.confident and res.score == pytest.approx(0.98)
