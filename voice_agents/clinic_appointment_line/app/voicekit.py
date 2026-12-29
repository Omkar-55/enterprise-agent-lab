# Copied from voice_agents/shared/voicekit.py by tools/sync_shared.py. Edit the shared file, then run that script.
"""voicekit: the shared fixes for what the voice demos' held-out misses had in common.

One file, copied into each demo as app/voicekit.py by tools/sync_shared.py so every demo folder still runs on its own.
It serves the offline (rules) brains; an LLM brain gets the caller's words unchanged.

1. Familiar requests in unfamiliar words, numbers and corrections
   prepare(text)      spoken numbers to digits ("one and a half kilos" -> "1.5 kilos", "O D five five one zero two" -> "OD55102",
                      "nineteen fifty nine" -> "1959"), self-corrections ("1978, no sorry, 1987" -> "1987"), "after lunch" -> "2 pm",
                      and plain-word hints for paraphrases ("push my appointment" adds "reschedule", "collapsed" adds "unresponsive").
2. The request gets lost
   remember_request() / pending_request()   keep what the caller asked for while the agent collects their details.
3. Speaking for someone else, or not answering the question asked
   third_party(text)  "I'm calling for my wife", "I'm Arun's manager", "you have the wrong number" -> who they are.
   turn_act(text)     yes / no / abandon ("never mind") / question / human, so a reply isn't filed as the answer to the wrong question.
"""

from __future__ import annotations

import re

_UNITS = {"zero": 0, "oh": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
_TEENS = {"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
          "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_HINDI_DIGITS = {"ek": 1, "do": 2, "teen": 3, "chaar": 4, "char": 4, "paanch": 5, "panch": 5, "chhe": 6, "saat": 7, "aath": 8, "nau": 9}
_WORDNUM = "|".join(list(_UNITS) + list(_TEENS) + list(_TENS))
_UNIT_AFTER = (r"(kg|kgs|kilo|kilos|kilograms?|grams?|thousand|hundred|lakh|lakhs|rupees|boxes|parcels|packets|cylinders|days|minutes|hours|"
               r"years|pm|am|o'?clock)")
_DAYS = "monday|tuesday|wednesday|thursday|friday|saturday|sunday|today|yesterday|tomorrow|tonight"
_VALUE = rf"(?:\b\d[\d.:/-]*\b|\b(?:{_DAYS}|subah|shaam|dopahar|morning|afternoon|evening|night|credit|debit|home|office)\b)"
_MARK = r"\b(?:no,? sorry|sorry,? no|sorry,? i mean|i mean|no wait|wait,? no|actually,? no|correction|nahi,? nahi|no,? no)\b"


def _num_words(tokens: list[str]) -> int | None:
    """'twenty five' -> 25, 'two thousand five hundred' -> 2500, 'fifteen thousand' -> 15000."""
    total, cur, seen = 0, 0, False
    for t in tokens:
        if t in _UNITS:
            cur += _UNITS[t]
        elif t in _TEENS:
            cur += _TEENS[t]
        elif t in _TENS:
            cur += _TENS[t]
        elif t == "hundred":
            cur = (cur or 1) * 100
        elif t in ("thousand", "lakh"):
            total += (cur or 1) * (1000 if t == "thousand" else 100000)
            cur = 0
        elif t == "and":
            continue
        else:
            return None
        seen = True
    return total + cur if seen else None


def _year(m: re.Match) -> str:
    a = {"nineteen": 19, "twenty": 20}[m.group(1).lower()]
    b = _TEENS.get(m.group(2).lower()) or _TENS.get(m.group(2).lower(), 0)
    c = _UNITS.get((m.group(3) or "").strip().lower(), 0) if b >= 20 else 0
    return str(a * 100 + b + c)


def _half(m: re.Match) -> str:
    base = float(m.group(1)) if m.group(1).isdigit() else _num_words([m.group(1).lower()])
    v = base + 0.5
    if m.group(2):
        return str(int(v * (1000 if "thousand" in m.group(2).lower() else 100000)))
    return f"{v:g}"


def _compound(m: re.Match) -> str:
    n = _num_words(m.group(0).lower().split())
    return str(n) if n is not None else m.group(0)


def _run(m: re.Match) -> str:
    toks = [x for x in re.split(r"[\s,-]+", m.group(0).strip()) if x]
    return "".join(str(_UNITS.get(x.lower(), _HINDI_DIGITS.get(x.lower(), x))) for x in toks)


_NUMBER_WORD = "|".join(list(_UNITS) + list(_TEENS) + list(_TENS) + ["hundred", "thousand", "lakh"])


def _number_run(m: re.Match) -> str:
    toks = [x for x in re.split(r"[\s-]+", m.group(0).lower()) if x and x != "and"]
    if all(x in _UNITS for x in toks):
        return m.group(0)                 # digit runs are joined later; lone "one" stays a word
    groups, cur = [], []
    for x in toks:
        # a tens or teens word straight after a finished group starts a new pair: "twenty three | forty five"
        if cur and (x in _TENS or x in _TEENS) and cur[-1] not in ("hundred", "thousand", "lakh") and not (cur[-1] in _TENS and False):
            groups.append(cur)
            cur = []
        elif cur and x in _UNITS and cur[-1] in _UNITS:
            groups.append(cur)
            cur = []
        cur.append(x)
    groups.append(cur)
    vals = [_num_words(g) for g in groups]
    if any(v is None for v in vals):
        return m.group(0)
    # a clock time said as two numbers: "six thirty" -> 6:30, "seven fifteen" -> 7:15 (phone pairs like "twenty three forty five" stay digits)
    if len(vals) == 2 and 1 <= vals[0] <= 12 and len(groups[0]) == 1 and groups[1][0] in list(_TENS) + list(_TEENS) and 10 <= vals[1] <= 59:
        return f"{vals[0]}:{vals[1]:02d}"
    return "".join(str(v) for v in vals) if len(vals) > 1 else str(vals[0])


def spoken_numbers(text: str) -> str:
    t = text
    # years: "nineteen eighty four", "nineteen fifty nine", "twenty nineteen"
    t = re.sub(r"\b(nineteen|twenty)\s+(ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|"
               r"fifty|sixty|seventy|eighty|ninety)(\s+(?:one|two|three|four|five|six|seven|eight|nine))?\b(?!\s+(?:thousand|hundred))", _year, t, flags=re.I)
    # "one and a half", "two and a half thousand"
    t = re.sub(rf"\b({_WORDNUM}|\d+)\s+and\s+a\s+half\b(\s+(?:thousand|lakh))?", _half, t, flags=re.I)
    # "double five" -> "five five"
    t = re.sub(r"\b(double|triple)\s+(\w+)", lambda m: " ".join([m.group(2)] * (2 if m.group(1).lower() == "double" else 3)), t, flags=re.I)
    # number words, as one value ("eighteen thousand six hundred" -> 18600, "twenty five" -> 25) or as spoken pairs
    # ("twenty three forty five" -> 2345); lone digit words ("no one hurt", "this one") are left alone
    t = re.sub(rf"\b(?:{_NUMBER_WORD})(?:(?:\s+and)?[\s-]+(?:{_NUMBER_WORD}))*\b", _number_run, t, flags=re.I)
    # runs of three or more single digits said one by one, English or Hindi: "five six zero zero three four", "chaar chaar ek"
    digit = "|".join(list(_UNITS) + list(_HINDI_DIGITS) + [str(i) for i in range(10)])
    t = re.sub(rf"\b(?:(?:{digit})[\s,-]+){{2,}}(?:{digit})\b", _run, t, flags=re.I)
    # a lone digit word before a unit: "one kilo", "three boxes"
    t = re.sub(rf"\b({'|'.join(_UNITS)})\b(?=\s*{_UNIT_AFTER}\b)", lambda m: str(_UNITS[m.group(1).lower()]), t, flags=re.I)
    # spelled letters before a number: "O D 55102" -> "OD55102", "E 1042" -> "E1042", "M P 50112" -> "MP50112"
    t = re.sub(r"\b((?:[B-HJ-Z] ){1,3})(\d{3,})\b", lambda m: m.group(1).replace(" ", "") + m.group(2), t)
    t = re.sub(r"\b((?:[B-HJ-Z] ){0,2}[B-HJ-Z])(\d{3,})\b", lambda m: m.group(1).replace(" ", "") + m.group(2), t)
    return t


_KINDS = [("number", r"\b\d[\d.:/-]*\b"), ("day", rf"\b(?:{_DAYS})\b"),
          ("part", r"\b(?:subah|shaam|dopahar|morning|afternoon|evening|night)\b"), ("card", r"\b(?:credit|debit)\b"), ("place", r"\b(?:home|office)\b")]


def _kind(token: str) -> str:
    return next((k for k, p in _KINDS if re.fullmatch(p, token, flags=re.I)), "other")


def apply_corrections(text: str) -> str:
    """'born 1978, no sorry 1987' -> 'born 1987'; 'yesterday, no sorry, on Sunday' -> 'on Sunday'; 'subah, nahi nahi, shaam' -> 'shaam'.
    Only the corrected value is dropped (the last one of the same kind before the correction), so the rest of the sentence stays."""
    text = re.sub(rf"\b(at|by|around|till|until)\s+({'|'.join(_UNITS)}|ten|eleven|twelve)\b",
                  lambda m: f"{m.group(1)} {_UNITS.get(m.group(2).lower(), _TEENS.get(m.group(2).lower()))}", text, flags=re.I)
    for _ in range(3):
        m = re.search(_MARK, text, flags=re.I)
        if not m:
            break
        before = text[: m.start()]
        after = re.sub(r"^[\s,]*(?:i mean|sorry|actually)\b[\s,]*", " ", text[m.end():], flags=re.I)
        new = re.search(_VALUE, after[:40], flags=re.I)
        if not new:
            break
        start = max(0, len(before) - 45)
        vals = list(re.finditer(_VALUE, before[start:], flags=re.I))
        same = [v for v in vals if _kind(v.group(0)) == _kind(new.group(0))] or vals
        if not same:
            break
        v = same[-1]
        text = (before[: start + v.start()] + before[start + v.end():]).rstrip(" ,") + " " + after.lstrip(" ,")
        text = re.sub(r"\s{2,}", " ", text).strip()
    return text


_TIME_WORDS = [
    (r"\bafter lunch\b(?!.{0,15}\b\d)", "2 pm"),
    (r"\bfirst thing (in the )?morning\b", "9 am"),
    (r"\b(end of (the )?day|after office|after work)\b(?!.{0,15}\b\d)", "6 pm"),
]

# paraphrase -> plain words most rules already know; appended to the text, never replacing what the caller said
_HINTS = [
    (r"\b(push|shift|postpone|prepone|bring forward)\b|\bcome\b.{0,25}\binstead\b|\bmove (my|the|his|her) (appointment|pickup|booking|slot|visit)\b",
     "reschedule"),
    (r"\b(collapsed|blacked out|isn'?t responding|not responding|won'?t wake|not waking up|went limp|is unconscious)\b", "unresponsive"),
    (r"\b(what time|when) (am i|are we) (seeing|meeting|booked|due)\b|\bwhat time is my\b", "when is my appointment"),
    (r"\b(there yet|reached yet|arrived yet|been delivered|kab (tak )?aayega|kab aayega|aaya nahi|nahi aaya|pahuncha nahi|pahunchi nahi|kahan hai)\b",
     "status where is"),
    (r"\b(don'?t (ever )?call|stop calling|never call|call mat karo|remove my number|take (me|my number) off)\b", "stop calling opt out"),
    (r"\b(why is there a|wrong|unfair|not paying the|remove the) (late )?(fee|charge|penalty)\b"
     r"|\b(fee|charge|penalty)\b.{0,15}\b(unfair|wrong|not fair|too high|incorrect)\b", "dispute"),
    (r"\bcall (me )?(after|at|around|in the|tomorrow|tonight|this evening|on)\b|\bring (me )?(after|later|tomorrow)\b", "call me back later"),
    (r"\b(wapas (karna|bhejna|lena)|send it back|take it back)\b", "return"),
    (r"\b(lost|stolen)\b.{0,25}\b(phone|laptop|mobile|tablet)\b|\b(phone|laptop|mobile)\b.{0,20}\b(lost|stolen)\b", "lost phone, stolen device"),
    (r"\b(clicked|opened|tapped)\b.{0,30}\b(link|attachment)\b|\b(weird|suspicious|fake|phishing|strange|odd|dodgy) (email|mail|message)\b",
     "phishing, suspicious email"),
    (r"\b(need|want|get|give me|set me up (on|with))\b.{0,20}\b(salesforce|sap|github|jira|payroll|confluence|tableau|workday)\b", "need access"),
]


def time_hints(text: str) -> str:
    out = text
    for pat, word in _TIME_WORDS:
        if re.search(pat, out, flags=re.I):
            out += f" {word}"
    # "evening around 7" / "7 in the evening": the hour is pm
    out = re.sub(r"(\b(?:evening|night|afternoon|after lunch|shaam|raat)\b[^.?!\d]{0,20}?\b)([1-9]|1[01])\b(?!\s*(?:am|pm|kg|kilo|:|\.\d))", r"\1\2 pm", out, flags=re.I)
    out = re.sub(r"\b([1-9]|1[01])\b(?=\s*(?:o'?clock\s*)?(?:in the|at|ko)\s*(?:evening|night|afternoon|shaam|raat)\b)", r"\1 pm", out, flags=re.I)
    return out


def hints(text: str) -> list[str]:
    return [word for pat, word in _HINTS if re.search(pat, text, flags=re.I)]


def prepare(text: str) -> str:
    """Everything a rules brain should read: numbers as digits, corrections applied, time words, paraphrase hints."""
    t = time_hints(apply_corrections(spoken_numbers(text)))
    extra = [h for h in hints(t) if h not in t.lower()]
    return t + (" (" + "; ".join(extra) + ")" if extra else "")


_THIRD = [
    ("wrong_number", r"\b(wrong number|no \w+ (lives )?here|doesn'?t live here|don'?t know (any|a|anyone called) \w+|not \w+'s (phone|number))\b"),
    ("receiver", r"\bi'?m the (receiver|recipient)\b"),
    ("manager", r"\b\w+'s (manager|boss|team lead)\b|\b(my|our) (report|team member|teammate|colleague) [a-z]+\b|\b(his|her) manager\b"),
    ("family", r"\b(calling|ringing|here) (for|on behalf of) (my )?(wife|husband|mother|father|mom|dad|son|daughter|brother|sister|grandmother|grandfather|aunt|uncle)\b"
               r"|\b(i'?m|this is) (his|her|their) (wife|husband|mother|father|mom|dad|son|daughter|brother|sister)\b"
               r"|\bmy (wife|husband|mother|father|son|daughter|brother|sister)('s)? (\w+ )?(order|account|appointment|claim|car|policy|card)\b"
               r"|\bmy (wife|husband) (ordered|asked|booked|has|had)\b"
               r"|\bmy (wife|husband|mother|father|mom|dad|son|daughter|brother|sister)('s)? .{0,25}\b(his|her|their) (\w+ )?(card|account|password|order|policy)\b"
               r"|\b(for|on) (him|her)\b.{0,20}\b(block|reset|cancel|unlock)\b|\b(block|reset|cancel|unlock) it for (him|her)\b"),
    ("friend", r"\b(i'?m|this is) (his|her|their) (friend|colleague|neighbour|neighbor)\b|\bleft (his|her) phone with me\b|\bon behalf of\b"),
]


def third_party(text: str) -> str | None:
    """Who the caller is when it isn't the customer themselves: wrong_number, receiver, manager, family, friend; else None."""
    low = text.lower()
    for kind, pat in _THIRD:
        if re.search(pat, low):
            return kind
    return None


_ACTS = {
    "abandon": r"\b(never ?mind|forget it|leave it|don'?t bother|not interested|skip it|cancel that|chhodo|rehne do)\b",
    "human": r"\b(real person|human|someone real|talk to (a|some)one|connect me to (a|some)one|a person)\b",
    "yes": r"\b(yes|yeah|yep|yup|sure|okay|ok|go ahead|please do|correct|right|haan|theek hai|bilkul|done)\b",
    "no": r"\b(no|nope|nah|not now|nahi|mat)\b",
    # Holding back at the moment of "shall I go ahead?": not a correction to make, so nothing should be done or re-asked.
    "decline": r"\b(not yet|let me (check|think)|on second thought|changed my mind|change of mind|hold off|"
               r"don'?t (book|do|register|file|send|order|go ahead|lock|block|cancel|submit|raise)\w*( (it|anything|that))?( yet)?|"
               r"i'?ll (keep it|sort it|handle it|think about it|do it (later|myself))|leave it|rehne do|baad mein|abhi nahi|not now|maybe later)\b",
}
_QUESTION_START = r"^\s*(is|are|can|could|will|would|do|does|did|should|what|when|where|why|how|which|who|kya|kab|kaise|kitna)\b"


def turn_act(text: str) -> set[str]:
    low = text.lower().strip()
    acts = {k for k, p in _ACTS.items() if re.search(p, low)}
    if low.endswith("?") or re.search(_QUESTION_START, low):
        acts.add("question")
    return acts


def remember_request(memory: dict, intent: str, text: str) -> None:
    """Keep the caller's first request while the agent asks for their details; later requests don't overwrite it."""
    memory.setdefault("_pending_request", {"intent": intent, "text": text})


def pending_request(memory: dict, pop: bool = True) -> dict | None:
    return memory.pop("_pending_request", None) if pop else memory.get("_pending_request")


_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def day_mentioned(text: str, today):
    """The date a caller means by 'today', 'tomorrow', 'day after', 'Thursday', 'next Monday', 'kal' (forward-looking); else None."""
    from datetime import timedelta
    low = text.lower()
    if re.search(r"\b(day after tomorrow|parson)\b", low):
        return today + timedelta(days=2)
    if re.search(r"\b(tomorrow|kal)\b", low):
        return today + timedelta(days=1)
    if re.search(r"\b(today|aaj|tonight)\b", low):
        return today
    m = re.search(r"\b(next )?(" + "|".join(_WEEKDAYS) + r")\b", low)
    if m:
        ahead = (_WEEKDAYS.index(m.group(2)) - today.weekday()) % 7 or 7
        return today + timedelta(days=ahead + (7 if m.group(1) and ahead < 7 and False else 0))
    return None


def wants_earliest(text: str) -> bool:
    return bool(re.search(r"\b(earliest|soonest|as soon as possible|asap|first available|whatever is first|jaldi)\b", text.lower()))


def past_day_mentioned(text: str, today):
    """The date a caller means when telling what already happened: 'yesterday', 'day before yesterday', 'on Sunday' (the last one)."""
    from datetime import timedelta
    low = text.lower()
    if re.search(r"\bday before yesterday\b", low):
        return today - timedelta(days=2)
    if re.search(r"\b(yesterday|last night|kal raat)\b", low):
        return today - timedelta(days=1)
    m = re.search(r"\b(last )?(" + "|".join(_WEEKDAYS) + r")\b", low)
    if m:
        back = (today.weekday() - _WEEKDAYS.index(m.group(2))) % 7
        return today - timedelta(days=back or 7)
    return None
