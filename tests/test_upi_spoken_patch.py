"""Regression tests for the spoken-UPI / amount / digital-arrest patch (from the ruko-live review)."""
from ruko.scam_intent import analyse_text, extract_upi


def test_multiword_spoken_upi():
    assert extract_upi("rahul help at the rate ybl") == "rahul.help@ybl"
    assert extract_upi("rahul dot help at the rate ybl") == "rahul.help@ybl"
    assert extract_upi("send to rahul.sharma@oksbi") == "rahul.sharma@oksbi"


def test_devanagari_spoken_upi():
    assert extract_upi("UPI ID है, राहुल हेल्प एट पेटीं") == "rahul.help@paytm"
    assert extract_upi("भेजिए Rajesh Verma 8 YBL") == "rajesh.verma@ybl"


def test_asr_misspelt_amounts():
    assert analyse_text("अभी तुरन्त पचास हाजार रुपय बहेज दो", use_llm=False).amount == 50000
    assert analyse_text("वेरिफिकेशन के लिए एक लाक्रुपय, तुरन्त इस यूप्याई पर भेजिए", use_llm=False).amount == 100000


def test_digital_arrest_whisper_transcript_is_high_risk():
    t = ("नमस्ते, मैं CBI से इंस्पक्तर शर्मा बोल रहा हूँ. आपके आदार काएड़ पर मनी लोंडरिंका केस है, और आप आप ही "
         "धिजितल अरेस्ट में है. किसी को भी मत बताये. वेरिफिकेशन के लिए एक लाक्रुपय, तुरन्त इस यूप्याई पर भेजिए, राजेश वर्मा, 8, YBL.")
    r = analyse_text(t, use_llm=False)
    assert r.scam_score >= 0.7 and r.money_ask and r.amount == 100000 and r.upi_id == "rajesh.varma@ybl"
