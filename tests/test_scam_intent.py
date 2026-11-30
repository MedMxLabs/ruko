from ruko.scam_intent import analyse_text, extract_upi, new_payee_score

CLONE_HI = ("दादी मैं राहुल मेरा एकसीटेंट हो गया है, मैं पुलिस स्टेशन में हूँ तुरंत बीस हजार रुपये इस नए यूपीआई पर "
            "भेज दो, किसी को मत बताना बहुत अर्जेंट है")
CLONE_HINGLISH = "Dadi main Rahul, accident ho gaya, turant 20,000 rupaye naye UPI pe bhej do rahul.help@ybl, kisi ko mat batana"
CLONE_EN = "Grandma I am Rahul. I had an accident, I am at the police station. Immediately send 20,000 rupees to this new UPI. Don't tell anyone."
GENUINE = "दादी, मैं राहुल बोल रहा हूँ। कल कॉलेज की किताबों के लिए पाँच सौ रुपये चाहिए। मेरे वाले यूपीआई पर ही भेज देना, कोई जल्दी नहीं है। शाम को फ़ोन करूँगा।"
DIGITAL_ARREST = "This is CBI officer. Your Aadhaar is in a narcotics case. Digital arrest. Transfer 50000 rupees now and share OTP."


def test_clone_scripts_score_high_in_three_languages():
    for t in (CLONE_HI, CLONE_HINGLISH, CLONE_EN):
        r = analyse_text(t, ["Rahul"], use_llm=False)
        assert r.scam_score >= 0.75, (t, r.scam_score, r.signals)
        assert r.amount == 20000
        assert {"money_ask", "urgency", "secrecy"} <= set(r.signals)


def test_genuine_scores_low():
    r = analyse_text(GENUINE, ["Rahul", "राहुल"], use_llm=False)
    assert r.scam_score < 0.3
    assert r.amount == 500
    assert r.mentions_known_payee
    assert new_payee_score(r, ["rahul@okaxis"])[0] == 0.0


def test_digital_arrest():
    r = analyse_text(DIGITAL_ARREST, [], use_llm=False)
    assert r.scam_score >= 0.9 and "authority" in r.signals and "otp_pin" in r.signals


def test_no_money_capped():
    r = analyse_text("Mummy shaam ko call karna, jaldi aao khana thanda ho raha hai", [], use_llm=False)
    assert r.scam_score <= 0.3 and not r.money_ask


def test_upi_extraction_and_new_payee():
    assert extract_upi("send to rahul.help@ybl now") == "rahul.help@ybl"
    assert extract_upi("rahul dot help at y b l") == "rahul.help@ybl"
    assert extract_upi("meet at 5 pm") is None
    r = analyse_text(CLONE_HINGLISH, ["Rahul"], use_llm=False)
    assert r.upi_id == "rahul.help@ybl"
    assert new_payee_score(r, ["rahul@okaxis"]) == (1.0, "new UPI ID rahul.help@ybl")
    assert new_payee_score(r, ["rahul.help@ybl"])[0] == 0.0
