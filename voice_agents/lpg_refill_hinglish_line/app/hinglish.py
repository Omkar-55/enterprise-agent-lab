"""Hindi-English mixed speech, as speech-to-text actually writes it, turned into something rules can read.

Callers in India switch languages mid-sentence ("cylinder book karna hai kal subah"), and the
browser's Hindi recogniser returns Devanagari ("सिलेंडर बुक करना है") while the English one returns
Roman letters with creative spellings ("silinder buking kardo"). This module:

1. transliterates Devanagari to Roman, with a lexicon for common words and a character fallback,
2. folds spelling variants into one form ("nahin", "nai", "nhi" -> "nahi"),
3. reads Hindi numbers and digits, including spoken consumer numbers ("chaar chaar ek shunya ..."),
4. reads relative days and parts of the day (aaj, kal, parson; subah, shaam),
5. tags intents and whether the caller is speaking Hinglish or English, so replies can match.

No model, no network: every rule is here and tested.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

# --- 1. Devanagari -> Roman -------------------------------------------------------------
_LEXICON = {
    "हाँ": "haan", "हां": "haan", "हा": "haan", "जी": "ji", "नहीं": "nahi", "नही": "nahi", "ना": "na",
    "सिलेंडर": "cylinder", "सिलिंडर": "cylinder", "सलेंडर": "cylinder", "गैस": "gas", "बुक": "book",
    "बुकिंग": "booking", "रिफिल": "refill", "डिलीवरी": "delivery", "लीक": "leak", "बदबू": "smell",
    "गंध": "smell", "कैंसिल": "cancel", "कैंसल": "cancel", "पैसे": "paise", "पैसा": "paise", "एक्स्ट्रा": "extra",
    "ज़्यादा": "zyada", "ज्यादा": "zyada", "आज": "aaj", "कल": "kal", "परसों": "parson", "सुबह": "subah",
    "शाम": "shaam", "दोपहर": "dopahar", "करना": "karna", "करो": "karo", "कर": "kar", "दो": "do", "दीजिए": "dijiye",
    "है": "hai", "हैं": "hain", "मेरा": "mera", "मेरी": "meri", "मुझे": "mujhe", "कब": "kab", "आएगा": "aayega",
    "आयेगा": "aayega", "आया": "aaya", "चाहिए": "chahiye", "ख़त्म": "khatam", "खत्म": "khatam", "हो": "ho",
    "गया": "gaya", "गई": "gayi", "रहा": "raha", "रही": "rahi", "क्या": "kya", "का": "ka", "की": "ki", "के": "ke",
    "को": "ko", "से": "se", "में": "mein", "और": "aur", "भी": "bhi", "अभी": "abhi", "तक": "tak", "ठीक": "theek",
    "बिल्कुल": "bilkul", "मत": "mat", "रुको": "ruko", "बात": "baat", "पता": "pata", "नंबर": "number",
    "कंज़्यूमर": "consumer", "कंज्यूमर": "consumer", "शून्य": "shunya", "एक": "ek", "तीन": "teen", "चार": "char",
    "पांच": "paanch", "पाँच": "paanch", "छह": "chhe", "छः": "chhe", "सात": "saat", "आठ": "aath", "नौ": "nau",
    "माँगे": "maange", "मांगे": "maange", "मांग": "maang", "बेकार": "bekar", "बकवास": "bakwas", "बार": "baar",
    "तीसरी": "teesri", "दूसरी": "doosri", "एजेंसी": "agency", "वाला": "wala", "वाले": "wale", "डिलीवरी बॉय": "delivery boy",
}
_VOWELS = {"अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऋ": "ri"}
_MATRAS = {"ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ृ": "ri",
           "ॅ": "e", "ॉ": "o"}
_CONS = {"क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
         "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
         "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
         "ष": "sh", "स": "s", "ह": "h", "क़": "q", "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "d", "ढ़": "dh", "फ़": "f"}
_DEVA_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_NUKTA = "़"


def _translit_word(w: str) -> str:
    out, i, pending_a = [], 0, False
    while i < len(w):
        ch = w[i]
        if i + 1 < len(w) and w[i + 1] == _NUKTA:
            ch, i = ch + _NUKTA, i + 1
        if ch in _CONS:
            if pending_a:
                out.append("a")
            out.append(_CONS[ch])
            pending_a = True
        elif ch in _MATRAS:
            out.append(_MATRAS[ch])
            pending_a = False
        elif ch == "्":
            pending_a = False
        elif ch in "ंँ":
            if pending_a:
                out.append("a")
            out.append("n")
            pending_a = False
        elif ch in _VOWELS:
            if pending_a:
                out.append("a")
            out.append(_VOWELS[ch])
            pending_a = False
        elif ch == "ः":
            out.append("h")
        else:
            if pending_a:
                out.append("a")
            out.append(ch)
            pending_a = False
        i += 1
    return "".join(out)  # a trailing inherent 'a' is dropped (schwa deletion), as Hindi speakers write it


def deva_to_roman(text: str) -> str:
    text = text.translate(_DEVA_DIGITS)
    for k in sorted(_LEXICON, key=len, reverse=True):
        if " " in k:
            text = text.replace(k, _LEXICON[k])
    return re.sub(r"[\u0900-\u097F]+", lambda m: _LEXICON.get(m.group(0), _translit_word(m.group(0))), text)


# --- 2. Spelling variants ---------------------------------------------------------------
_VARIANTS = {
    "haan": ["ha", "haa", "han", "haanji", "hanji", "hn", "hanh"],
    "nahi": ["nahin", "nai", "nahee", "naheen", "nhi", "nahiin", "nehi"],
    "cylinder": ["silinder", "silendar", "silender", "cilinder", "sylinder", "cylender", "silinda", "cylindar", "salendar", "silindar"],
    "booking": ["buking", "bukking", "bookin"], "book": ["buk", "bukk"],
    "delivery": ["dilivery", "delivary", "dilevery", "deliveri", "dilivari"],
    "aayega": ["ayega", "aaega", "aega", "aayegi", "aaegi", "ayegi", "aayega", "aaygea"],
    "cancel": ["cancil", "kensal", "kancel", "cansel", "kainsal"],
    "paise": ["paisa", "paisay", "pese", "paisey", "rupay", "rupaye", "rupees"],
    "zyada": ["jyada", "jada", "zada", "jyaada", "zyaada"], "extra": ["ekstra", "xtra"],
    "kal": ["kl", "kall"], "parson": ["parso", "parsoon", "parsun"], "aaj": ["aj", "aaj"],
    "subah": ["subha", "subeh", "suba", "subhah"], "shaam": ["sham", "shām"], "dopahar": ["dopeher", "dopehar", "dupahar"],
    "karna": ["krna"], "karo": ["kro", "kardo", "kar do", "kar dijiye", "kar dena", "karvado", "karwa do"],
    "chahiye": ["chaiye", "chahie", "chahye", "chaahiye"], "khatam": ["khatm", "khtm", "khattam", "khatham"],
    "theek": ["thik", "thick", "teek", "theekh"], "smell": ["smel", "badbu", "badboo", "gandh"],
    "leak": ["leek", "lik"], "mera": ["mra", "meraa"], "number": ["nambar", "numbar", "no."],
    "consumer": ["kanjumar", "consumar", "konsumer", "kansumer"], "agency": ["ajency", "agensi", "ejency"],
    "address": ["adres", "adress", "addres"], "shunya": ["sunya", "shoonya", "zero", "jero"],
}
_FOLD = {v: k for k, vs in _VARIANTS.items() for v in vs if " " not in v}
_FOLD_PHRASES = {v: k for k, vs in _VARIANTS.items() for v in vs if " " in v}

# --- 3. Numbers -------------------------------------------------------------------------
DIGIT_WORDS = {"shunya": "0", "ek": "1", "do": "2", "teen": "3", "char": "4", "chaar": "4", "paanch": "5", "panch": "5",
               "chhe": "6", "chah": "6", "che": "6", "saat": "7", "aath": "8", "nau": "9",
               "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8",
               "nine": "9", "oh": "0", "zero": "0"}
NUMBERS = {"ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "chhe": 6, "saat": 7, "aath": 8, "nau": 9,
           "das": 10, "gyarah": 11, "barah": 12, "terah": 13, "chaudah": 14, "pandrah": 15, "solah": 16, "bees": 20,
           "pachees": 25, "tees": 30, "dedh": 1.5, "dhai": 2.5, "dhaai": 2.5}


def hindi_number(text: str) -> float | None:
    """'saade teen' -> 3.5, 'sava do' -> 2.25, 'paune paanch' -> 4.75, 'dhai' -> 2.5, '12' -> 12."""
    t = text.lower()
    m = re.search(r"\b(saade|sade|sava|sawa|paune|pone)\s+(\w+)\b", t)
    if m and m.group(2) in NUMBERS:
        base = NUMBERS[m.group(2)]
        return base + {"saade": .5, "sade": .5, "sava": .25, "sawa": .25}.get(m.group(1), -.25)
    m = re.search(r"\b(\d+(?:\.\d+)?)\b", t)
    if m:
        return float(m.group(1))
    for w in re.findall(r"[a-z]+", t):
        if w in NUMBERS:
            return float(NUMBERS[w])
    return None


def digit_string(text: str) -> str:
    """Consumer numbers are read out digit by digit, often in Hindi and with 'double': 'chaar chaar ek shunya
    shunya do teen' or 'four double four one zero zero two three' -> '4410023'."""
    toks, out = re.findall(r"[a-z]+|\d+", text.lower()), []
    i = 0
    while i < len(toks):
        t = toks[i]
        if t in ("double", "dabal", "dubble") and i + 1 < len(toks):
            nxt = toks[i + 1]
            d = DIGIT_WORDS.get(nxt, nxt if nxt.isdigit() else "")
            out.append(d * 2)
            i += 2
            continue
        if t.isdigit():
            out.append(t)
        elif t in DIGIT_WORDS:
            out.append(DIGIT_WORDS[t])
        i += 1
    return "".join(out)


# --- 4. Days and parts of the day -------------------------------------------------------
_WEEKDAYS = {"somvar": 0, "monday": 0, "mangalvar": 1, "tuesday": 1, "budhvar": 2, "wednesday": 2, "guruvar": 3,
             "thursday": 3, "shukravar": 4, "friday": 4, "shanivar": 5, "saturday": 5, "ravivar": 6, "sunday": 6, "itvaar": 6}


def day_from(text: str, today: date) -> date | None:
    t = text.lower()
    if re.search(r"\b(parson|day after tomorrow)\b", t):
        return today + timedelta(days=2)
    if re.search(r"\b(kal|tomorrow)\b", t):   # in a booking, "kal" means tomorrow
        return today + timedelta(days=1)
    if re.search(r"\b(aaj|today)\b", t):
        return today
    for w, n in _WEEKDAYS.items():
        if re.search(rf"\b{w}\b", t):
            return today + timedelta(days=(n - today.weekday()) % 7 or 7)
    return None


def part_of_day(text: str) -> str | None:
    t = text.lower()
    if re.search(r"\b(subah|morning)\b", t):
        return "subah"
    if re.search(r"\b(shaam|evening|dopahar|afternoon)\b", t):
        return "shaam"
    return None


# --- 5. Intents and language ------------------------------------------------------------
INTENTS = [
    ("leak", r"\b(leak|leakage|smell|gas aa rahi|gas nikal\w*|hissing)\b"),
    ("extra_money", r"\b((extra|zyada|more) (paise|money|charge\w*)|(paise|money) (zyada|extra)|(zyada|extra) maang\w*|(paise|money|tip) (maang\w*|manga\w*|asked|liye|le liye)|"
                    r"overcharg\w*|asked (for )?(extra|more))\b"),
    ("status", r"\b(kab aayega|kab tak|kab milega|status|kahan hai|where is|not (yet )?(come|delivered|arrived)|"
               r"nahi aaya|abhi tak nahi|when will)\b"),
    ("cancel", r"\bcancel\b"),
    ("address", r"\b(address|pata badal\w*|shift\w*|transfer|new connection|naya connection|dusra connection)\b"),
    ("price", r"\b(kitne ka|kitna (lagega|paisa|hoga|padega)|price|rate|cost|how much)\b"),
    ("agent", r"\b(agency se baat|kisi se baat|insaan|real person|human|manager|staff se baat|talk to (someone|a person))\b"),
    ("book", r"\b(book|booking|refill|cylinder (chahiye|bhej\w*|de do|do)|bhej\w*( do)? cylinder|gas (chahiye|khatam)|khatam ho gaya|"
             r"naya cylinder|new cylinder|order)\b"),
]
YES = re.compile(r"\b(haan|ji haan|haan ji|theek hai|ok|okay|yes|yeah|karo|bilkul|sahi hai|sure|done|confirm|chalega)\b")
NO = re.compile(r"\b(nahi|no|mat karo|ruko|wait|abhi nahi|not now|rehne do)\b")
ANGRY = re.compile(r"\b(bakwas|bekar|pagal|faltu|ghatiya|fed up|pareshan|teesri baar|kitni baar|third time|useless|"
                   r"worst|hadd hai|shame)\b")
_HINDI_MARKERS = {"hai", "hain", "kar", "karna", "karo", "chahiye", "nahi", "haan", "kab", "mera", "meri", "mujhe",
                  "kya", "ki", "ka", "ke", "ko", "se", "aur", "bhi", "abhi", "aaj", "kal", "parson", "ji", "ho", "gaya",
                  "raha", "rahi", "subah", "shaam", "wala", "wale", "ne", "tak", "theek", "aayega", "khatam", "dijiye", "mein", "baat"}


@dataclass
class Heard:
    raw: str
    text: str                      # normalised Roman
    intents: list[str] = field(default_factory=list)
    yes: bool = False
    no: bool = False
    angry: bool = False
    style: str = "en"              # "hi" (Hinglish) or "en"
    devanagari: bool = False
    digits: str = ""
    day: date | None = None
    part: str | None = None


def normalise(text: str) -> str:
    t = deva_to_roman(text).lower()
    for v, k in sorted(_FOLD_PHRASES.items(), key=lambda kv: -len(kv[0])):
        t = re.sub(rf"\b{re.escape(v)}\b", k, t)
    words = re.findall(r"[a-z]+|\d+|[^\sa-z\d]", t)
    return re.sub(r"\s+([,.?!])", r"\1", " ".join(_FOLD.get(w, w) for w in words)).strip()


def hear(raw: str, today: date) -> Heard:
    t = normalise(raw)
    words = re.findall(r"[a-z]+", t)
    hi = sum(w in _HINDI_MARKERS for w in words)
    deva = bool(re.search(r"[\u0900-\u097F]", raw))
    return Heard(
        raw=raw, text=t, intents=[name for name, pat in INTENTS if re.search(pat, t)],
        yes=bool(YES.search(t)), no=bool(NO.search(t)), angry=bool(ANGRY.search(t)),
        style="hi" if deva or hi >= 1 else "en", devanagari=deva, digits=digit_string(t),
        day=day_from(t, today), part=part_of_day(t))
