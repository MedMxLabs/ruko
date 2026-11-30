"""Understand the elder's short spoken replies, and read numbers/amounts back.

Rules (fail-safe):
  * A STOP word ("ruko", "cancel", "rok do", ...) anywhere wins -> NO.
  * YES words only -> YES.  NO words only -> NO.
  * Both, neither, silence -> UNCLEAR (payment stays on hold).
"""
from __future__ import annotations

import re
import unicodedata

YES = "yes"
NO = "no"
UNCLEAR = "unclear"

# Words are matched as whole tokens after normalisation (lower-case, nukta/chandrabindu folded).
YES_WORDS = {
    # Hindi / Hinglish
    "haan", "han", "haa", "ha", "haanji", "hanji", "haji", "haan ji", "ji haan", "jee haan", "bilkul", "theek", "thik",
    "sahi", "bhejo", "bhej", "bhejdo", "kardo", "karo ji",
    "हाँ", "हां", "हा", "हाँजी", "हांजी", "हाजी", "जी हाँ", "जी हां", "बिल्कुल", "बिलकुल", "ठीक", "सही", "भेजो", "भेज",
    # English
    "yes", "yeah", "yep", "ok", "okay", "sure", "confirm", "send", "correct", "right",
    # Marathi
    "ho", "hoy", "हो", "होय", "पाठवा",
    # Tamil
    "aamaam", "aama", "amam", "aamam", "sari", "ஆமாம்", "ஆமா", "சரி", "அனுப்பு",
    # Bengali
    "hyan", "hya", "hyaan", "haan go", "হ্যাঁ", "হাঁ", "হ্যা", "ঠিক", "পাঠাও",
}
NO_WORDS = {
    "nahi", "nahin", "nai", "na", "naa", "mat", "nako", "galat", "no", "nope", "dont", "don't", "wrong", "block",
    "नहीं", "नही", "ना", "मत", "गलत", "नको", "नाही",
    "vendaam", "vendam", "venda", "illai", "illa", "வேண்டாம்", "வேணாம்", "இல்லை", "இல்ல",
    "না", "না না", "নাহ",
}
STOP_WORDS = {
    "ruko", "ruk", "ruk jao", "roko", "rok", "rok do", "rokdo", "cancel", "stop", "band karo", "bandh karo", "thairo",
    "रुको", "रुक", "रुक जाओ", "रोको", "रोक", "रोक दो", "कैंसल", "कैन्सल", "बंद करो", "स्टॉप", "थांबा", "थांब",
    "நிறுத்து", "நில்லு", "রুকো", "থামো", "বন্ধ",
}
# Weak "yes" words only count if a clear yes word is not contradicted.
_PUNCT = re.compile(r"[\u0964\u0965.,!?;:\"'()\[\]{}…|\-–—/\\]+")


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "").lower()
    # fold common Devanagari variants: nukta, chandrabindu -> anusvara
    text = text.replace("\u093c", "").replace("\u0901", "\u0902")
    text = _PUNCT.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def _fold(words: set[str]) -> set[str]:
    return {normalise(w) for w in words}


_YES = _fold(YES_WORDS)
_NO = _fold(NO_WORDS)
_STOP = _fold(STOP_WORDS)


def _hits(norm: str, lexicon: set[str]) -> list[str]:
    tokens = norm.split()
    found = []
    for phrase in lexicon:
        parts = phrase.split()
        n = len(parts)
        for i in range(len(tokens) - n + 1):
            if tokens[i : i + n] == parts:
                found.append(phrase)
                break
    return found


def parse_yes_no(text: str | None) -> dict:
    """Return {"intent": yes|no|unclear, "stop": bool, "matched": [...]}"""
    norm = normalise(text or "")
    if not norm:
        return {"intent": UNCLEAR, "stop": False, "matched": [], "reason": "silence"}
    stop = _hits(norm, _STOP)
    if stop:
        return {"intent": NO, "stop": True, "matched": stop, "reason": "stop word"}
    yes = _hits(norm, _YES)
    no = _hits(norm, _NO)
    # "mat bhejo" / "nahi bhejna" -> negated send: NO
    if yes and no:
        if set(yes) <= {"bhejo", "bhej", "bhejdo", "send", "भेजो", "भेज", "kardo", "sahi", "सही", "theek", "ठीक"}:
            return {"intent": NO, "stop": False, "matched": no, "reason": "negated"}
        return {"intent": UNCLEAR, "stop": False, "matched": yes + no, "reason": "both yes and no"}
    if no:
        return {"intent": NO, "stop": False, "matched": no, "reason": "no word"}
    if yes:
        return {"intent": YES, "stop": False, "matched": yes, "reason": "yes word"}
    return {"intent": UNCLEAR, "stop": False, "matched": [], "reason": "no yes/no word"}


# ---------------------------------------------------------------- numbers ----
_UNITS = {
    # romanised Hindi
    "ek": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "paach": 5, "chhe": 6,
    "chhah": 6, "che": 6, "saat": 7, "sat": 7, "aath": 8, "ath": 8, "nau": 9, "no": None, "das": 10, "gyarah": 11,
    "barah": 12, "baarah": 12, "terah": 13, "chaudah": 14, "pandrah": 15, "solah": 16, "satrah": 17, "atharah": 18,
    "unnis": 19, "bees": 20, "bis": 20, "pachees": 25, "pachchis": 25, "tees": 30, "tis": 30, "chalis": 40,
    "chaalis": 40, "chalees": 40, "pachas": 50, "pachaas": 50, "saath": 60, "sattar": 70, "assi": 80, "nabbe": 90,
    "dedh": 1.5, "dhai": 2.5, "dhaai": 2.5,
    # Devanagari
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "छह": 6, "छः": 6, "छे": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10,
    "ग्यारह": 11, "बारह": 12, "तेरह": 13, "चौदह": 14, "पंद्रह": 15, "पन्द्रह": 15, "सोलह": 16, "सत्रह": 17,
    "अठारह": 18, "उन्नीस": 19, "बीस": 20, "भीस": 20, "पच्चीस": 25, "तीस": 30, "चालीस": 40, "पचास": 50, "साठ": 60,
    "सत्तर": 70, "अस्सी": 80, "नब्बे": 90, "डेढ": 1.5, "ढाई": 2.5,
    # English
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "twentyfive": 25, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_UNITS = {normalise(k): v for k, v in _UNITS.items() if v is not None}
_MULT = {
    "sau": 100, "so": 100, "hundred": 100, "सौ": 100,
    "hazaar": 1000, "hazar": 1000, "hajar": 1000, "hajaar": 1000, "hazzar": 1000, "thousand": 1000, "k": 1000,
    "हजार": 1000, "हज़ार": 1000, "हज़ार": 1000,
    "lakh": 100000, "lac": 100000, "lakhs": 100000, "लाख": 100000,
}
_MULT = {normalise(k): v for k, v in _MULT.items()}
_CURRENCY = {normalise(w) for w in ["rupaye", "rupay", "rupees", "rupee", "rs", "inr", "₹", "रुपये", "रुपए", "रुपै", "रुपय", "रूपय", "रुपे", "रूपै", "रुपया", "रूपये", "रूपए", "rupiya", "rupaiya", "ரூபாய்", "টাকা", "রুপি"]}
_DIGIT_RE = re.compile(r"^\d[\d,]*(\.\d+)?$")


_FUZZY = [  # how ASR often spells colloquial amounts ("paanso" = 500)
    (re.compile(r"पा[\u0902\u0901न]?[ज्च]*\s?स[ोौ](?=\s|$|[,.।])"), "पांच सौ"),
    (re.compile(r"\b(paan|pan|paach|panch)\s?so\b"), "paanch sau"),
]


def _tokenise_numbers(text: str) -> list[str]:
    t = unicodedata.normalize("NFC", text or "").lower()
    t = t.replace("\u093c", "").replace("\u0901", "\u0902")
    for rx, rep in _FUZZY:
        t = rx.sub(rep, t)
    t = t.replace("₹", " ₹ ")
    t = re.sub(r"(?<=\d),(?=\d)", "", t)          # 20,000 -> 20000
    t = re.sub(r"(\d)(k)\b", r"\1 k", t)            # 20k -> 20 k
    t = re.sub(r"(\d)([^\d\s.])", r"\1 \2", t)      # 500rs -> 500 rs
    t = re.sub(r"[\u0964\u0965,!?;:\"'()\[\]{}…|\-–—/\\]", " ", t)
    t = re.sub(r"\.(?!\d)", " ", t)
    return t.split()


def extract_amounts(text: str) -> list[dict]:
    """Find money-like numbers. Returns [{"value": int, "currency_hint": bool}] in order of appearance."""
    toks = _tokenise_numbers(text)
    out: list[dict] = []
    i = 0
    while i < len(toks):
        tok = toks[i]
        if not (_DIGIT_RE.match(tok) or tok in _UNITS or (tok in _MULT and tok not in {"so", "k"})):
            i += 1
            continue
        total, current, used, j = 0.0, 0.0, False, i
        while j < len(toks):
            t = toks[j]
            if _DIGIT_RE.match(t):
                if current and not used:
                    break
                current += float(t)
                used = True
            elif t in _UNITS:
                current += float(_UNITS[t])
                used = True
            elif t in _MULT and (used or t not in {"so", "k"}):
                m = _MULT[t]
                if m == 100:
                    current = (current or 1) * 100
                else:
                    total += (current or 1) * m
                    current = 0
                used = True
            else:
                break
            j += 1
        value = int(round(total + current))
        prev_tok = toks[i - 1] if i > 0 else ""
        next_tok = toks[j] if j < len(toks) else ""
        hint = prev_tok in _CURRENCY or next_tok in _CURRENCY
        digits_only = j - i == 1 and _DIGIT_RE.match(toks[i]) is not None
        if value > 0 and not (digits_only and len(toks[i].replace(",", "")) >= 9):  # phone numbers aren't amounts
            out.append({"value": value, "currency_hint": hint})
        i = max(j, i + 1)
    return out


def best_amount(text: str) -> int | None:
    amts = extract_amounts(text)
    if not amts:
        return None
    hinted = [a["value"] for a in amts if a["currency_hint"]]
    pool = hinted or [a["value"] for a in amts if a["value"] >= 10]
    return max(pool) if pool else None


_HI_WORDS = {1: "एक", 2: "दो", 3: "तीन", 4: "चार", 5: "पाँच", 6: "छह", 7: "सात", 8: "आठ", 9: "नौ", 10: "दस",
             11: "ग्यारह", 12: "बारह", 15: "पंद्रह", 20: "बीस", 25: "पच्चीस", 30: "तीस", 40: "चालीस", 50: "पचास",
             60: "साठ", 70: "सत्तर", 75: "पचहत्तर", 80: "अस्सी", 90: "नब्बे"}
_HI_ROMAN = {1: "ek", 2: "do", 3: "teen", 4: "chaar", 5: "paanch", 6: "chhah", 7: "saat", 8: "aath", 9: "nau",
             10: "das", 11: "gyaarah", 12: "baarah", 15: "pandrah", 20: "bees", 25: "pachchees", 30: "tees",
             40: "chaalees", 50: "pachaas", 60: "saath", 70: "sattar", 75: "pachhattar", 80: "assi", 90: "nabbe"}


def format_inr(n: int) -> str:
    """Indian digit grouping: 120000 -> 1,20,000"""
    s = str(int(n))
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail


def _words(n: int, table: dict[int, str], hundred: str, thousand: str, lakh: str) -> str | None:
    parts = []
    for unit, name in ((100000, lakh), (1000, thousand), (100, hundred)):
        q, n = divmod(n, unit)
        if q:
            if q not in table:
                return None
            parts.append(f"{table[q]} {name}")
    if n:
        if n not in table:
            return None
        parts.append(table[n])
    return " ".join(parts) if parts else None


def amount_readback(n: int, lang: str = "hi", roman: bool = False) -> str:
    """'Bees hazaar rupaye' style read-back. Falls back to grouped digits when words get complicated."""
    n = int(n)
    if lang == "hi" or lang == "mr":
        if roman:
            w = _words(n, _HI_ROMAN, "sau", "hazaar", "lakh")
            return f"{w or format_inr(n)} rupaye"
        w = _words(n, _HI_WORDS, "सौ", "हज़ार", "लाख")
        return f"{w or format_inr(n)} रुपये"
    if lang == "ta":
        return f"{format_inr(n)} ரூபாய்"
    if lang == "bn":
        return f"{format_inr(n)} টাকা"
    return f"{format_inr(n)} rupees"


_DIGIT_WORDS = {
    "zero": "0", "jiro": "0", "shunya": "0", "sunya": "0", "shoonya": "0", "शून्य": "0", "जीरो": "0", "ज़ीरो": "0",
    "one": "1", "ek": "1", "एक": "1", "two": "2", "do": "2", "दो": "2", "three": "3", "teen": "3", "tin": "3", "तीन": "3",
    "four": "4", "char": "4", "chaar": "4", "चार": "4", "five": "5", "paanch": "5", "panch": "5", "पांच": "5",
    "six": "6", "chhe": "6", "chhah": "6", "छह": "6", "छः": "6", "seven": "7", "saat": "7", "sat": "7", "सात": "7",
    "eight": "8", "aath": "8", "आठ": "8", "nine": "9", "nau": "9", "no": "9", "नौ": "9",
}
_DIGIT_WORDS = {normalise(k): v for k, v in _DIGIT_WORDS.items()}


def extract_phone(text: str) -> str | None:
    """Collect spoken digits ("nau aath 98...") into an Indian mobile number."""
    digits = []
    toks = normalise(text).replace("+91", " ").split()
    i = 0
    while i < len(toks):
        t = toks[i]
        if t in {"double", "dabal", "डबल"} and i + 1 < len(toks):
            nxt = toks[i + 1]
            d = nxt if nxt.isdigit() and len(nxt) == 1 else _DIGIT_WORDS.get(nxt)
            if d:
                digits += [d, d]
                i += 2
                continue
        if t.isdigit():
            digits.append(t)
        elif t in _DIGIT_WORDS:
            digits.append(_DIGIT_WORDS[t])
        i += 1
    s = "".join(digits)
    if s.startswith("91") and len(s) == 12:
        s = s[2:]
    if s.startswith("0") and len(s) == 11:
        s = s[1:]
    if len(s) > 10:  # ASR sometimes repeats a trailing digit: take the first valid mobile number
        m = re.search(r"[6-9]\d{9}", s)
        s = m.group(0) if m else s
    return s if len(s) == 10 and s[0] in "6789" else None


def digits_readback(phone: str, lang: str = "hi") -> str:
    names = {
        "hi": ["शून्य", "एक", "दो", "तीन", "चार", "पाँच", "छह", "सात", "आठ", "नौ"],
        "en": ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"],
    }.get(lang)
    if not names:
        return " ".join(phone)
    return ", ".join(names[int(c)] for c in phone if c.isdigit())


def extract_name(text: str) -> str | None:
    """First word that is not a number/filler, e.g. 'Rahul, 98...' -> 'Rahul'."""
    fillers = {"mera", "mere", "naam", "name", "is", "hai", "beta", "pota", "number", "ka", "ki", "aur", "my", "son",
               "मेरा", "मेरे", "नाम", "है", "बेटा", "बेटे", "पोता", "नंबर", "का", "की", "और"}
    for tok in normalise(text).split():
        if tok in fillers or tok.isdigit() or tok in _DIGIT_WORDS or tok in _UNITS:
            continue
        if len(tok) >= 2:
            return tok[:1].upper() + tok[1:]
    return None
