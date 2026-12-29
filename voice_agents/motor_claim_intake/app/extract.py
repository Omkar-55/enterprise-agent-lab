"""Pull claim facts out of how people describe an accident on the phone.

"Someone rear-ended me at the Silk Board signal last night around 9, nobody's hurt but the boot won't
close" carries the type, place, day, time, injuries and part of the damage. This module reads those so
the agent asks only for what's still missing.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

_DIG = {"zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
        "eight": "8", "nine": "9"}
_LETTERS = {"ay": "A", "bee": "B", "see": "C", "cee": "C", "dee": "D", "ee": "E", "ef": "F", "jay": "J", "kay": "K",
            "el": "L", "em": "M", "en": "N", "pee": "P", "ar": "R", "es": "S", "tee": "T", "ex": "X", "why": "Y", "zed": "Z"}
_PLATE = re.compile(r"\b([A-Z]{2})\s?(\d{1,2})\s?([A-Z]{1,3})\s?(\d{3,4})\b")
_POLICY = re.compile(r"\bM\s?P\s?-?\s?(\d{5})\b", re.I)


def compact_spoken(text: str) -> str:
    """'K A zero five M N two two three one' -> 'KA05MN2231'; 'double two' -> '22'. Other words are kept."""
    toks, out, i = re.findall(r"[A-Za-z]+|\d+|\S", text), [], 0
    while i < len(toks):
        t = toks[i].lower()
        if t == "double" and i + 1 < len(toks):
            d = _DIG.get(toks[i + 1].lower(), toks[i + 1] if toks[i + 1].isdigit() else "")
            if d:
                out.append(("\x00" + d * 2))
                i += 2
                continue
        if t in _DIG:
            out.append("\x00" + _DIG[t])
        elif toks[i].isalpha() and toks[i].isupper() and len(toks[i]) <= 3:   # "KA", "EX", "MN" as written
            out.append("\x00" + toks[i])
        elif t in _LETTERS or (len(t) == 1 and t.isalpha() and toks[i].isupper()):
            out.append("\x00" + _LETTERS.get(t, toks[i].upper()))
        else:
            out.append(" " + toks[i])
        i += 1
    s = "".join(out)
    return re.sub(r"(\x00[A-Z0-9]+)+", lambda m: " " + m.group(0).replace("\x00", ""), s).strip()


def policy_ref(text: str) -> tuple[str, str] | None:
    """('policy', 'MP-50112') or ('vehicle', 'KA05MN2231')."""
    c = compact_spoken(text)
    m = _POLICY.search(c) or _POLICY.search(re.sub(r"\s+", "", c))
    if m:
        return "policy", f"MP-{m.group(1)}"
    m = _PLATE.search(c.upper())
    if m:
        return "vehicle", "".join(m.groups())
    return None


def last_four(text: str) -> str | None:
    c = compact_spoken(text)
    c = _PLATE.sub(" ", c.upper())
    c = _POLICY.sub(" ", c)
    m = re.findall(r"(?<!\d)(\d{4})(?!\d)", c)
    return m[-1] if m else None


def incident_type(low: str) -> str | None:
    if re.search(r"\b(stolen|theft|stole|missing from|someone took (my|the) car)\b", low):
        return "theft"
    if re.search(r"\b(flood\w*|water\w* (entered|inside)|submerged|waterlogg\w*)\b", low):
        return "flood"
    if re.search(r"\b(fire|caught fire|burnt|burned|smoke)\b", low):
        return "fire"
    if re.search(r"\b(windscreen|windshield|glass)\b.{0,20}\b(crack\w*|broke\w*|shatter\w*|chip\w*)\b", low):
        return "glass"
    if re.search(r"\b(scratch\w*|keyed|vandal\w*|smashed (the )?window)\b", low):
        return "vandalism"
    if re.search(r"\b(hit|rammed|reversed into|backed into|ran into|drove into|rear[- ]ended|crash\w*|collid\w*|accident|bumped|dashed|banged|skid\w*|overturn\w*|dent\w*)\b", low):
        return "collision"
    return None


_WORDNUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def when(low: str, now: datetime) -> str | None:
    today = now.date()
    d: date | None = None
    if re.search(r"\b(just now|just happened|just had|right now|an hour ago|hours? ago|this morning|today|few minutes ago)\b", low):
        d = today
    elif re.search(r"\b(last night|yesterday)\b", low):
        d = today - timedelta(days=1)
    elif m := re.search(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten) days? ago\b", low):
        d = today - timedelta(days=int(m.group(1)) if m.group(1).isdigit() else _WORDNUM[m.group(1)])
    elif re.search(r"\blast week\b", low):
        d = today - timedelta(days=7)
    elif m := re.search(r"\b(?:on (?:the )?)?(\d{1,2})(?:st|nd|rd|th)?(?: of)? (december|dec|january|jan|november|nov)\b", low):
        mon = {"dec": 12, "december": 12, "jan": 1, "january": 1, "nov": 11, "november": 11}[m.group(2)]
        year = today.year if mon <= today.month else today.year - 1
        d = date(year, mon, int(m.group(1)))
    elif m := re.search(r"\bon (?:the )?(\d{1,2})(?:st|nd|rd|th)\b", low):
        day = int(m.group(1))
        d = today.replace(day=day) if day <= today.day else (today.replace(day=1) - timedelta(days=1)).replace(day=day)
    return d.isoformat() if d else None


def time_of_day(low: str) -> str | None:
    m = re.search(r"\b(?:around|about|at)?\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm|in the morning|in the evening|at night)\b", low)
    if m:
        h = int(m.group(1)) % 12 + (12 if m.group(3) in ("pm", "in the evening", "at night") else 0)
        return f"{h:02d}:{m.group(2) or '00'}"
    for word, hhmm in (("last night", "21:00"), ("this morning", "08:00"), ("evening", "19:00"), ("afternoon", "15:00")):
        if word in low:
            return hhmm + " (approx.)"
    return None


_PLACE_WORDS = r"(road|rd|junction|flyover|signal|highway|expressway|circle|layout|nagar|street|main|cross|market|mall|parking|basement|toll|bridge|nh ?\d+|ring road)"


def location(text: str) -> str | None:
    low = text.lower()
    if re.search(r"\b(outside|in front of) (my|our) (house|home|building|gate)\b|\bin (my|our) (parking|basement|garage|society)\b", low):
        return "the caller's home"
    m = re.search(r"\b(nh|sh) ?(\d{1,3})\b", low)
    if m:
        return f"{m.group(1).upper()} {m.group(2)}"
    m = re.search(rf"\b(?:at|near|on|in|outside|opposite)\s+(?:the\s+)?([a-z0-9][a-z0-9 .'-]{{1,40}}?\b{_PLACE_WORDS}\b)", low)
    if m:
        return m.group(1).strip().title()
    # Named places that speech-to-text capitalises: "at Majestic", "near Silk Board"
    m = re.search(r"\b(?:at|near|in|outside|opposite)\s+((?:[A-Z][\w']*(?:\s|$)){1,3})", text)
    if m and not re.match(r"(MP|KA|MH|I)\b", m.group(1)):
        return m.group(1).strip()
    return None


def injuries(low: str) -> bool | None:
    if re.search(r"\b(no one|nobody|noone|none of us) (is |was |got )?(hurt|injured)|\bno injur\w*|\beveryone('s| is) (fine|ok|okay|safe)|"
                 r"\b(we'?re|i'?m|we are|i am) (all )?(fine|ok|okay|safe|not hurt)\b|\bnot injured\b|\bonly the car\b|"
                 r"\b(rider|driver|he|she|everyone|they|all of us|we all)( is| was| are|'s)? (fine|ok|okay|safe|unhurt|not hurt)\b|nobody was in the car", low):
        return False
    if re.search(r"\b(hurt|injur\w*|bleeding|ambulance|hospital|fracture\w*|unconscious|stitches|pain in)\b", low):
        return True
    return None


def drivable(low: str) -> bool | None:
    if re.search(r"\b(can'?t (be )?driv\w*|cannot drive|not drivable|undrivable|won'?t start|not starting|doesn'?t start|need (a )?tow\w*|"
                 r"tow (it|the car)|stuck|leaking (oil|coolant)|radiator|airbags? (went off|deployed|opened)|wheel (came off|is bent))\b", low):
        return False
    if re.search(r"\b(drove (it )?(home|back|here)|drivable|can (still )?drive|it runs|(it|car|she) drives|drives (fine|ok|okay)|fine to drive|still running|driving it|minor)\b", low):
        return True
    return None


def other_vehicle(text: str, own: str | None) -> str | None:
    c = compact_spoken(text).upper()
    for m in _PLATE.finditer(c):
        p = "".join(m.groups())
        if p != own:
            return p
    return None


def mentions_other_party(low: str) -> bool:
    return bool(re.search(r"\b(another|other|a|the) (car|bike|truck|lorry|bus|auto|scooter|cab|vehicle|driver)\b.{0,20}\b(hit|rammed|bumped|crash\w*|dashed)|"
                          r"\b(hit|rammed|bumped|crashed into|dashed into|bumped into) (a|another|the) (car|bike|truck|bus|auto|scooter|cab|pedestrian|cyclist)\b|"
                          r"\brear[- ]ended\b|\bsomeone (hit|rammed|bumped)\b", low))


def fir_number(text: str) -> str | None:
    m = re.search(r"\b(?:fir|f i r|police (?:complaint|report|case))\b\D{0,20}(\d[\d/ -]{2,12}\d)", compact_spoken(text), re.I)
    return re.sub(r"[ -]", "", m.group(1)) if m else None


def still_on_road(low: str) -> bool:
    return bool(re.search(r"\b(still on the (road|highway|flyover)|in the middle of the road|on the highway (right )?now|just happened|"
                          r"right now|standing (next to|on) the (road|highway))\b", low))
