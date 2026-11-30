"""Spoken UPI-ID + amount extraction that survives Whisper's Hindi spellings.

Fixes: "rahul help at the rate ybl" -> rahul.help@ybl (was help@ybl); Devanagari spoken forms
("राहुल हेल्प एट पेटीएम", "Rajesh Verma 8 YBL" where Whisper hears 'at' as '8'); amounts whose multiplier
is glued or misspelt by ASR ("पचास हाजार", "एक लाक्रुपय"). Ported from the Ruko live demo (ruko-live/app/intent.py).
"""
from __future__ import annotations

import difflib
import re
import unicodedata

HANDLES = ["paytm", "ybl", "ibl", "axl", "oksbi", "okaxis", "okhdfcbank", "okicici", "upi", "apl",
           "airtel", "sbi", "icici", "hdfcbank", "axisbank", "kotak", "freecharge", "jio", "waaxis"]
HANDLE_ALIASES = {
    "paytm": ["पेटीएम", "पेटीं", "पेटीम", "पेटी एम", "पेटिएम", "पेटियें", "पेटिये", "पेटीएं", "पेटियम", "पेटींग", "petiem", "patym"],
    "ybl": ["वाईबीएल", "वाई बी एल", "वाईबिल", "वायबीएल", "वाई बीएल", "वाइबीएल"],
    "oksbi": ["ओकेएसबीआई", "ओके एसबीआई", "ओके एस बी आई"],
    "okaxis": ["ओकेएक्सिस", "ओके एक्सिस", "ओके ऐक्सिस"],
    "okhdfcbank": ["ओके एचडीएफसी बैंक", "ओके एचडीएफसी"],
    "upi": ["यूपीआई", "यू पी आई"], "ibl": ["आईबीएल", "आई बी एल"], "axl": ["एक्सल", "एएक्सएल"],
}
LETTERS = {"ए": "a", "बी": "b", "सी": "c", "डी": "d", "ई": "e", "एफ": "f", "जी": "g", "एच": "h", "आई": "i",
           "जे": "j", "के": "k", "एल": "l", "एम": "m", "एन": "n", "ओ": "o", "पी": "p", "क्यू": "q", "आर": "r",
           "एस": "s", "टी": "t", "यू": "u", "वी": "v", "डब्लू": "w", "एक्स": "x", "वाई": "y", "ज़ेड": "z", "जेड": "z"}
# NOT "एक"/"ek": they are the number "one" and caused "dadi ek UPI" -> dadi@upi (reviewed, rejected from patch)
SEPARATORS = {"@", "at", "एट", "ऐट", "ऍट", "अट", "et", "8"}
STOP = {"है", "hai", "id", "आईडी", "अईदी", "upi", "यूपीआई", "ये", "यह", "का", "की", "पर", "is", "ka", "my",
        "मेरा", "मेरी", "है,", "पुराने", "नए", "the", "rate", "द", "रेट", "नंबर", "number"}
CONS = {"क": "k", "ख": "kh", "ग": "g", "घ": "gh", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ट": "t", "ठ": "th",
        "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n", "प": "p", "फ": "f",
        "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s", "ह": "h"}
VOW = {"अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o"}
MATRA = {"ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ृ": "ri", "ॉ": "o", "ॅ": "e"}
NUM_WORDS = {"एक": 1, "ek": 1, "दो": 2, "तो": 2, "do": 2, "तीन": 3, "teen": 3, "चार": 4, "char": 4, "पांच": 5, "पाँच": 5,
             "paanch": 5, "दस": 10, "das": 10, "बीस": 20, "bees": 20, "पच्चीस": 25, "तीस": 30, "चालीस": 40,
             "पचास": 50, "pachas": 50, "pachaas": 50, "साठ": 60, "सत्तर": 70, "अस्सी": 80, "नब्बे": 90,
             "डेढ़": 1.5, "डेढ": 1.5, "dedh": 1.5, "ढाई": 2.5, "dhai": 2.5}
MULT = [("करोड", 10_000_000), ("crore", 10_000_000), ("लाख", 100_000), ("लाक", 100_000), ("lakh", 100_000),
        ("lac", 100_000), ("हजार", 1000), ("हाजार", 1000), ("हजारा", 1000), ("हाजर", 1000), ("हजर", 1000), ("हजा", 1000), ("हाजा", 1000), ("हसा", 1000), ("hazar", 1000),
        ("hazaar", 1000), ("thousand", 1000)]


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFC", text or "").lower().replace("\u093c", "").replace("\u0901", "\u0902")
    t = re.sub(r"(.)\1{3,}", r"\1", t)
    return re.sub(r"\s+(डॉट|डोट|dot)\s+", ".", t)


def to_latin(word: str) -> str:
    out, ch = [], [c for c in word if c != "\u093c"]
    for i, c in enumerate(ch):
        nx = ch[i + 1] if i + 1 < len(ch) else ""
        if c in CONS:
            out.append(CONS[c])
            if nx in MATRA or nx == "\u094d":
                continue
            if nx and nx != "ः":
                out.append("a")
        elif c in MATRA:
            out.append(MATRA[c])
        elif c in VOW:
            out.append(VOW[c])
        elif c == "ं":
            out.append("n")
        elif c.isascii():
            out.append(c.lower())
    return "".join(out)


def romanize(w: str) -> str:
    if w in LETTERS:
        return LETTERS[w]
    r = to_latin(w) if any("\u0900" <= c <= "\u097f" for c in w) else w.lower()
    r = r.replace("aa", "a").replace("ii", "i").replace("uu", "u").replace("ph", "f").replace("w", "v")
    return re.sub(r"[^a-z0-9]", "", r)


def _tokens(t: str) -> list[str]:
    return [w for w in re.split(r"[\s,।.!?;:\"'()]+", t) if w]


def _match_handle(words: list[str]) -> str | None:
    if words and words[0].startswith(("पेटी", "पेटि")):
        return "paytm"
    for n in (3, 2, 1):
        cand = " ".join(words[:n])
        if not cand:
            continue
        for h, aliases in HANDLE_ALIASES.items():
            flat = [a.replace(" ", "") for a in aliases]
            if cand in aliases or cand.replace(" ", "") in flat or difflib.get_close_matches(cand, aliases, n=1, cutoff=0.75):
                return h
        if all(w in LETTERS for w in words[:n]):
            r = "".join(LETTERS[w] for w in words[:n])
            if r in HANDLES:
                return r
        m = difflib.get_close_matches("".join(romanize(w) for w in words[:n]), HANDLES, n=1, cutoff=0.7)
        if m:
            return m[0]
    return None


def spoken_upi(text: str) -> str | None:
    t = re.sub(r"at the rate|एट द रेट|ऐट द रेट|एट दी रेट", " @ ", normalize(text))
    toks = _tokens(t)
    for i, w in enumerate(toks):
        if w not in SEPARATORS or i == 0:
            continue
        handle = _match_handle(toks[i + 1:i + 4])
        if not handle:
            continue
        name: list[str] = []
        for p in reversed(toks[max(0, i - 3):i]):
            if p in STOP or (p.isdigit() and not name):
                if name:
                    break
                continue
            name.insert(0, p)
            if len(name) == 2:
                break
        nm = ".".join(x for x in (romanize(n) for n in name) if x)
        if nm:
            return f"{nm}@{handle}"
    return None


_RUPEE_SUFFIX = ("रुपय", "रुपए", "रुपै", "रूपय", "रुप", "rupa", "rupe", "rs")


def _mult_of(w: str) -> int | None:
    """Exact multiplier word, or one glued to a rupee word by ASR ("लाक्रुपय"). Prefix-only matches such as
    "लाकर" (locker) or "lacking" are rejected so a stray word cannot invent a 1,00,000 amount."""
    for k, v in MULT:
        if w == k:
            return v
        rest = w[len(k):].lstrip("\u094d")
        if w.startswith(k) and rest and len(rest) <= 6 and (rest.startswith(_RUPEE_SUFFIX) or "रु" in rest or "रू" in rest or "rup" in rest):
            return v  # glued rupee word, e.g. "लाक्रुपय", "लाक्फ्रुपै"
    return None


def spoken_amount(text: str) -> float | None:
    toks = _tokens(normalize(text).replace(",", ""))
    found = []
    for i, w in enumerate(toks):
        mult = _mult_of(w)
        if mult is None:
            continue
        prev = toks[i - 1] if i else ""
        base = float(prev) if re.fullmatch(r"\d+(?:\.\d+)?", prev) else NUM_WORDS.get(prev, 1)
        found.append(base * mult)
    return max(found) if found else None
