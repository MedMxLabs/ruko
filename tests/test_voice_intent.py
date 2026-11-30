import pytest

from ruko.voice_intent import (amount_readback, best_amount, digits_readback, extract_name, extract_phone,
                               format_inr, parse_yes_no)


@pytest.mark.parametrize("text", ["haan", "Haan bhejo", "haanji", "ha", "yes", "ho", "aamaam", "हाँ", "हां जी",
                                  "हाँ, भेज दो", "ji haan", "theek hai", "ஆமாம்", "হ্যাঁ", "होय", "OK send", "हा, बेज दो."])
def test_yes(text):
    assert parse_yes_no(text)["intent"] == "yes"


@pytest.mark.parametrize("text", ["nahi", "na", "nahin bhai", "vendaam", "mat bhejo", "नहीं", "नहीं, रुको",
                                  "no", "வேண்டாம்", "না", "नको", "nahi bhejna"])
def test_no(text):
    assert parse_yes_no(text)["intent"] == "no"


@pytest.mark.parametrize("text", ["ruko", "Cancel karo", "रुको", "rok do", "stop", "haan ruko"])
def test_stop_words_always_win(text):
    r = parse_yes_no(text)
    assert r["intent"] == "no" and r["stop"] is True


@pytest.mark.parametrize("text", ["", None, "   ", "hmm", "pata nahi haan", "kya bola?", "शायद"])
def test_unclear_or_silence_never_yes(text):
    assert parse_yes_no(text)["intent"] in {"unclear", "no"}
    assert parse_yes_no(text)["intent"] != "yes"


def test_substrings_do_not_count():
    # "hai" must not be read as "ha"; "nana" is not "na"
    assert parse_yes_no("hai")["intent"] == "unclear"
    assert parse_yes_no("nana ji")["intent"] == "unclear"


@pytest.mark.parametrize("text,amount", [
    ("तुरंत 20,000 रुपये भेज दो", 20000), ("bees hazaar rupaye", 20000), ("बीस हज़ार", 20000),
    ("पाँच सौ रुपये चाहिए", 500), ("500 rupaye", 500), ("Rs. 500", 500), ("₹1,20,000", 120000),
    ("do hazaar paanch sau rupaye", 2500), ("dedh lakh", 150000), ("send 2k now", 2000),
    ("Immediately send 20,000 rupees", 20000), ("तुरंक भीस हजार रुपै इस नहीं उप्याई पर भेज दो", 20000),
    ("किताबों के लिए पाज्सो रुपय चाहिए", 500), ("paanso rupaye", 500),
])
def test_amounts(text, amount):
    assert best_amount(text) == amount


def test_phone_is_not_an_amount():
    assert best_amount("mera number 9876543210 hai") is None


def test_amount_readback():
    assert amount_readback(20000, "hi", roman=True) == "bees hazaar rupaye"
    assert amount_readback(20000, "hi") == "बीस हज़ार रुपये"
    assert amount_readback(500, "hi") == "पाँच सौ रुपये"
    assert amount_readback(500, "hi", roman=True) == "paanch sau rupaye"
    assert amount_readback(120000, "hi") == "एक लाख बीस हज़ार रुपये"
    assert amount_readback(1234, "hi") == "1,234 रुपये"  # falls back to digits rather than risk a wrong word
    assert amount_readback(20000, "en") == "20,000 rupees"
    assert amount_readback(20000, "ta").endswith("ரூபாய்")


def test_amount_roundtrip_readback_then_parse():
    for n in (500, 2000, 2500, 20000, 50000, 100000):
        assert best_amount(amount_readback(n, "hi")) == n
        assert best_amount(amount_readback(n, "hi", roman=True)) == n


def test_format_inr():
    assert format_inr(1200000) == "12,00,000"
    assert format_inr(999) == "999"


def test_phone_and_name():
    assert extract_phone("Rahul, nau aath saat chhe paanch chaar teen do ek zero") == "9876543210"
    assert extract_phone("राहुल 98765 43210") == "9876543210"
    assert extract_phone("+91 98765 43210") == "9876543210"
    assert extract_phone("राहुल, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0, 9") == "9876543210"
    assert extract_phone("123") is None
    assert extract_name("Rahul, 9876543210") == "Rahul"
    assert extract_name("मेरा नाम राहुल है") == "राहुल"
    assert digits_readback("98", "hi") == "नौ, आठ"
