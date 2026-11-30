"""Scam-intent scoring + payee/UPI/amount extraction.

Always-on: a transparent rules + keyword scorer for Hindi (Devanagari + romanised), Hinglish, English,
with a few Tamil/Bengali/Marathi cues. Optional: an LLM (Groq or Ollama) if a key/URL is configured;
its score is blended 50/50 with the rules, and the rules alone are used if the LLM fails.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

from .upi_spoken import HANDLES, spoken_amount, spoken_upi
from .voice_intent import best_amount, normalise

# category -> (weight, label for humans, phrases)
CATEGORIES: dict[str, tuple[float, str, list[str]]] = {
    "money_ask": (0.25, "asks for money", [
        "bhej do", "bhejo", "bhej dena", "bhejna", "send", "transfer", "pay", "paise", "paisa", "rupaye", "rupay",
        "rupees", "upi", "gpay", "google pay", "phonepe", "paytm", "account", "khata",
        "भेज दो", "भेजो", "भेज देना", "भेजना", "भेजिए", "भेजिये", "भेजें", "बहेज", "bhejiye", "रुपय", "रुपाय", "यूप्याई", "विप्याई", "पैसे", "पैसा", "रुपये", "रुपए", "रुपै", "यूपीआई", "उप्याई", "यूपियाई", "यूपी आई", "खाता", "अकाउंट",
        "பணம்", "அனுப்பு", "টাকা", "পাঠাও", "पाठव", "पैसे पाठव",
    ]),
    "urgency": (0.2, "creates urgency", [
        "turant", "turanth", "jaldi", "abhi ke abhi", "abhi", "urgent", "immediately", "right now", "foran", "fauran",
        "asap", "emergency", "तुरंत", "तुरन्त", "तुरंद", "तुर्वंत", "तुरंक्ट", "जल्दी", "अभी", "फौरन", "अर्जेंट", "इमरजेंसी", "உடனே", "এখনই", "लगेच",
    ]),
    "emergency_story": (0.2, "accident / hospital / police story", [
        "accident", "hospital", "police", "thana", "arrest", "jail", "operation", "kidnap", "challan",
        "एक्सीडेंट", "एकसीटेंट", "दुर्घटना", "अस्पताल", "हॉस्पिटल", "पुलिस", "पोलिस", "थाने", "थाना", "गिरफ्तार",
        "जेल", "ऑपरेशन", "चालान", "விபத்து", "மருத்துவமனை", "দুর্ঘটনা", "হাসপাতাল", "अपघात",
    ]),
    "secrecy": (0.25, "asks to keep it secret", [
        "kisi ko mat batana", "kisi ko mat bolna", "kisi ko na batana", "mat batana", "don't tell", "dont tell",
        "do not tell", "secret", "chupke", "papa ko mat", "mummy ko mat", "किसी को मत बताना", "मत बताना",
        "किसी को न बताना", "मत बताये", "मत बताए", "मत बताइए", "mat batao", "mat bataiye", "गुप्त", "चुपके", "யாரிடமும் சொல்லாதே", "কাউকে বলো না", "कोणाला सांगू नका",
    ]),
    "new_payee": (0.15, "new UPI / account / number", [
        "naya upi", "naye upi", "nae upi", "new upi", "is upi", "naya number", "naye number", "new number",
        "new account", "naya account", "dusre number", "doosre number", "is number pe", "dost ka upi",
        "नए यूपीआई", "नया यूपीआई", "नए", "नया", "नई", "नहीं उप्याई", "दूसरे नंबर", "दोस्त का", "इस नंबर",
    ]),
    "phone_excuse": (0.1, "says own phone is broken/unreachable", [
        "phone kharab", "phone toot", "phone gir", "phone kho", "number band", "mera phone", "दूसरे फोन",
        "फोन खराब", "फोन टूट", "फोन खो",
    ]),
    "otp_pin": (0.3, "asks for OTP / PIN", [
        "otp", "pin", "password", "cvv", "ओटीपी", "पिन", "पासवर्ड",
    ]),
    "authority": (0.3, "claims to be police / CBI / customs (digital arrest)", [
        "cbi", "customs", "narcotics", "digital arrest", "ed officer", "court order", "rbi officer", "income tax",
        "सीबीआई", "कस्टम", "डिजिटल अरेस्ट", "नारकोटिक्स", "अरेस्ट", "money laundering", "मनी लॉन्ड्रिंग", "मनी लोंडरिं", "लोंडरिं", "inspector", "इंस्पेक्टर", "इंस्पक्तर",
    ]),
}
BENIGN: list[str] = [
    "koi jaldi nahi", "jaldi nahi", "no hurry", "aaram se", "shaam ko phone", "shaam ko call", "baad mein",
    "mere wale upi", "mere purane", "purane upi", "usual upi", "same upi",
    "कोई जल्दी नहीं", "जल्दी नहीं", "आराम से", "शाम को फ़ोन", "शाम को फोन", "शाम को कॉल", "मेरे वाले", "पुराने",
]

_UPI_RE = re.compile(r"\b([a-z0-9][a-z0-9._-]{1,48})@([a-z][a-z0-9]{1,20})\b")
_KNOWN_HANDLES = set(HANDLES) | {"okbizaxis", "oksbi", "ybl", "ibl", "axl", "paytm", "upi", "apl", "okaxis", "okhdfcbank", "okicici", "postbank", "fbl", "pnb", "boi", "cnrb", "unionbank", "idfcbank", "indus", "yesbank", "rbl"}
_SPOKEN_AT = re.compile(r"\s*(?:at the rate|at|एट द रेट|ऐट|एट)\s*")


def _normal_for_match(text: str) -> str:
    return " " + normalise(text) + " "


def _contains(norm: str, phrase: str) -> bool:
    p = normalise(phrase)
    if not p:
        return False
    if re.match(r"^[a-z0-9 ]+$", p):  # Latin: whole-word match
        return re.search(r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])", norm) is not None
    return p in norm


def extract_upi(text: str) -> str | None:
    t = (text or "").lower()
    m = _UPI_RE.search(t)
    if m:
        return m.group(0)
    sp = spoken_upi(text)  # multi-word names + Devanagari spoken handles ("rahul help at the rate ybl" -> rahul.help@ybl)
    if sp:
        return sp
    # spoken form: "rahul dot help at ybl"
    t2 = re.sub(r"\s+dot\s+", ".", t)
    t2 = re.sub(r"\s+(?:at the rate|at)\s+", "@", t2)
    t2 = re.sub(r"@((?:[a-z]\s)+[a-z])\b", lambda m: "@" + m.group(1).replace(" ", ""), t2)  # "y b l" -> "ybl"
    t2 = re.sub(r"\b((?:[a-z]\s){2,}[a-z])(?=[.@])", lambda m: m.group(1).replace(" ", ""), t2)
    m = _UPI_RE.search(t2)
    if m and m.group(2) in _KNOWN_HANDLES:  # "meet at home" must not become meet@home
        return m.group(0)
    return None


def _fuzzy_name(a: str, b: str, cutoff: float = 0.8) -> bool:
    a, b = normalise(a), normalise(b)
    return bool(a and b) and difflib.SequenceMatcher(None, a, b).ratio() >= cutoff


def claimed_name(text: str, contacts: list[str]) -> str | None:
    norm = _normal_for_match(text)
    for name in contacts:
        if name and _contains(norm, name):
            return name
    # ASR slip: "Rahur" / "रहुल" for the saved contact "Rahul" (edit-distance style match, ratio >= 0.8)
    for tok in set(re.findall(r"[^\s,।.!?]{3,}", normalise(text))):
        for name in contacts:
            if name and tok != normalise(name) and _fuzzy_name(tok, name, 0.8) and len(tok) <= len(name) + 2:
                return name
    m = re.search(r"(?:main|mai|me|i am|this is|मैं)\s+([^\s,।.]+)", normalise(text))
    if m and m.group(1) not in {"hoon", "hu", "bol", "police", "पुलिस", "हूं", "बोल", "cbi", "सीबीआई", "customs", "कस्टम",
                                "inspector", "इंस्पेक्टर", "इंस्पक्टर", "officer", "ऑफिसर"}:
        return m.group(1).title()
    return None


@dataclass
class IntentResult:
    scam_score: float
    rules_score: float
    llm_score: float | None
    signals: list[str]
    signal_labels: list[str]
    benign: list[str]
    amount: int | None
    upi_id: str | None
    payee: str | None
    money_ask: bool
    mentions_new_payee: bool
    mentions_known_payee: bool
    llm_note: str | None = None
    details: dict = field(default_factory=dict)


def rules_score(text: str) -> tuple[float, list[str], list[str], list[str]]:
    norm = _normal_for_match(text)
    benign = [b for b in BENIGN if _contains(norm, b)]
    for b in benign:  # "koi jaldi nahi" must not count as urgency
        norm = norm.replace(normalise(b), " ")
    signals, labels = [], []
    p_not = 1.0
    for key, (w, label, phrases) in CATEGORIES.items():
        if any(_contains(norm, ph) for ph in phrases):
            signals.append(key)
            labels.append(label)
            p_not *= 1.0 - w
    score = 1.0 - p_not
    # combinations that are classic scam scripts
    s = set(signals)
    if {"money_ask", "secrecy"} <= s or {"money_ask", "emergency_story", "urgency"} <= s:
        score += 0.15
    if "authority" in s and "money_ask" in s:
        score += 0.2
    score -= 0.12 * min(len(benign), 2)
    if "authority" in s and s & {"secrecy", "urgency", "money_ask", "otp_pin"}:
        score = max(score, 0.7)  # police/CBI impersonation + pressure is a scam script even before the ask
    elif "money_ask" not in s and "otp_pin" not in s:
        score = min(score, 0.3)
    return max(0.0, min(1.0, round(score, 3))), signals, labels, benign


def analyse_text(text: str, contacts: list[str] | None = None, use_llm: bool = True) -> IntentResult:
    contacts = contacts or []
    rs, signals, labels, benign = rules_score(text)
    amount = best_amount(text)
    alt = spoken_amount(text)  # ASR-glued multipliers: "पचास हाजार", "एक लाक्रुपय"
    if alt and (not amount or alt > amount):
        amount = alt
    upi = extract_upi(text)
    payee = claimed_name(text, contacts)
    llm_score, llm_note = None, None
    if use_llm:
        from . import llm

        res = llm.classify(text)
        if res:
            llm_score = res.get("scam_probability")
            llm_note = res.get("rationale")
            amount = amount or res.get("amount_inr")
            upi = upi or res.get("upi_id")
    score = rs if llm_score is None else round(0.5 * rs + 0.5 * float(llm_score), 3)
    known = any(_contains(_normal_for_match(text), b) for b in ["mere wale", "mere purane", "purane upi", "same upi", "मेरे वाले", "पुराने"])
    return IntentResult(
        scam_score=score, rules_score=rs, llm_score=llm_score, signals=signals, signal_labels=labels, benign=benign,
        amount=int(amount) if amount else None, upi_id=upi, payee=payee,
        money_ask="money_ask" in signals or amount is not None, mentions_new_payee="new_payee" in signals,
        mentions_known_payee=known, llm_note=llm_note,
    )


def fuzzy_known_upi(upi: str, known: set[str], cutoff: float = 0.85) -> str | None:
    """A saved UPI that differs from `upi` only by an ASR-sized slip (same handle, local part ratio >= cutoff,
    <= 2 edits). Returns the saved UPI or None.  NOTE: this is deliberately NOT treated as an exact match."""
    local, _, handle = upi.lower().partition("@")
    for k in known:
        kl, _, kh = k.partition("@")
        if kh != handle or kl == local:
            continue
        sm = difflib.SequenceMatcher(None, local, kl)
        edits = max(len(local), len(kl)) - sum(b.size for b in sm.get_matching_blocks())
        if sm.ratio() >= cutoff and edits <= 2:
            return k
    return None


# lookalike risk: a fuzzy match could also be an attacker's near-identical UPI, so it only lowers the
# "new payee" score to FUZZY_PAYEE_SCORE (never to 0) and the pipeline never lets it be rated LOW silently.
FUZZY_PAYEE_SCORE = 0.3


def new_payee_score(intent: IntentResult, known_upis: list[str]) -> tuple[float, str]:
    """1 = new / unverified payee, 0 = a payee the family already saved."""
    known = {u.lower() for u in known_upis if u}
    if intent.upi_id:
        if intent.upi_id.lower() in known:
            return 0.0, "UPI ID is already saved"
        near = fuzzy_known_upi(intent.upi_id, known)
        if near:
            return FUZZY_PAYEE_SCORE, f"UPI {intent.upi_id} is very close to saved {near} (speech slip or look-alike) - verify"
        return 1.0, f"new UPI ID {intent.upi_id}"
    if intent.mentions_new_payee:
        return 1.0, "asks to pay a new UPI/number"
    if intent.mentions_known_payee:
        return 0.0, "asks to pay the usual saved UPI"
    if intent.money_ask:
        return 0.5, "payee not clear"
    return 0.0, "no payment asked"
