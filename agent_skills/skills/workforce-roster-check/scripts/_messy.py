"""Shared readers for the ways real exports write things.

One copy lives in agent_skills/shared/_messy.py and is tested there (tests/test_messy_helpers.py). Each skill that
uses it carries an identical copy in its own scripts/ folder, because a Claude Code plugin installs every skill on its
own; a test fails if any copy drifts from this one.

The rule throughout: read a value when the way it is written leaves one meaning, and raise ValueError naming the value
when it does not. Nothing here guesses month-first dates, and nothing turns an unreadable amount into zero.
Standard library only.
"""
import csv
import io
import json
import re
from datetime import date, datetime

__all__ = ["read_text", "read_json", "strip_fences", "read_rows", "snake", "key", "code", "match", "split_list",
           "amount", "percent", "integer", "parse_date", "parse_time", "yes_no"]


# ---------- files

def read_text(path):
    """File text without a byte-order mark and with \\n line ends."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        return f.read().replace("\r\n", "\n").replace("\r", "\n")


def read_json(path):
    return json.loads(read_text(path))


def strip_fences(text):
    """Code pasted inside ```lang fences (from a chat or a doc) without the fences."""
    t = text.strip().lstrip("\ufeff")
    m = re.match(r"^```[\w+-]*\s*\n(.*?)\n?```\s*$", t, re.S)
    return m.group(1) if m else text


def snake(s):
    """'Qty Ordered', 'qty-ordered' and ' QTY_ORDERED ' are all qty_ordered."""
    return re.sub(r"[^0-9a-z]+", "_", (s or "").strip().lower()).strip("_")


def read_rows(path, comment="#"):
    """CSV rows as dicts with snake_case headers and trimmed cells. Skips blank rows (including rows of bare commas),
    comment lines and repeated header rows. Returns (rows, skipped) where skipped counts what was left out."""
    lines = [ln for ln in read_text(path).split("\n")]
    reader = csv.reader(io.StringIO("\n".join(lines)))
    header, out, skipped = None, [], 0
    for r in reader:
        cells = [c.strip() for c in r]
        if not any(cells):
            continue
        if comment and cells[0].startswith(comment):
            continue
        if header is None:
            header = [snake(c) for c in cells]
            continue
        if [snake(c) for c in cells] == header:
            skipped += 1
            continue
        out.append({h: (cells[i] if i < len(cells) else "") for i, h in enumerate(header) if h})
    return out, skipped


# ---------- names, codes and labels

def key(s):
    """For comparing names and words: case, punctuation and extra spaces ignored. 'Sara  Lim.' is 'sara lim'."""
    return " ".join(re.sub(r"[^\w\s]", " ", (s or "").casefold()).split())


def code(s):
    """For identifiers like SKUs, GSTINs and employee ids: trimmed and in capitals."""
    return (s or "").strip().upper()


def match(value, known, aliases=None):
    """The entry of `known` that `value` names, ignoring case, spaces, hyphens and underscores, or None.
    `aliases` maps other spellings (in any case) to an entry of `known`."""
    k = snake(value)
    for kn in known:
        if snake(kn) == k:
            return kn
    for alias, kn in (aliases or {}).items():
        if snake(alias) == k:
            return kn
    return None


def split_list(s):
    """'a;b', 'a, b', 'a | b' and 'a/b' are ['a', 'b']."""
    return [p.strip() for p in re.split(r"[;,|/\n]", s or "") if p.strip()]


# ---------- numbers

_CURRENCY = re.compile(r"^(?:rs\.?|inr|usd|eur|gbp|₹|\$|€|£)\s*", re.I)
_CURRENCY_END = re.compile(r"\s*(?:inr|usd|eur|gbp|₹|\$|€|£)$", re.I)


def amount(s, field="amount"):
    """'₹ 1,20,000.50', 'Rs. 450', '$390.29', '(1,200)' and '-1200' read as numbers; blank is None.
    Anything else raises ValueError naming the field and the value."""
    if s is None:
        return None
    if isinstance(s, (int, float)) and not isinstance(s, bool):
        return float(s)
    t = str(s).strip()
    if not t:
        return None
    neg = t.startswith("(") and t.endswith(")")
    if neg:
        t = t[1:-1].strip()
    t = _CURRENCY_END.sub("", _CURRENCY.sub("", t))
    if t.startswith("-"):
        neg, t = not neg, t[1:].strip()
        t = _CURRENCY.sub("", t)
    t = t.replace(",", "").replace(" ", "")
    if not re.fullmatch(r"\d+(?:\.\d+)?|\.\d+", t):
        raise ValueError(f"{field}: {s!r} is not a number this script can read")
    v = float(t)
    return -v if neg else v


def percent(s, field="percent"):
    """'2.1%', '2.1' and ' 2.1 % ' read as 2.1 (the number as written, not divided by 100)."""
    if isinstance(s, str):
        s = s.strip().rstrip("%").strip()
    return amount(s, field)


def integer(s, field="count"):
    """'50,112' and '50112.0' read as 50112; '50,112.5' raises."""
    v = amount(s, field)
    if v is None:
        return None
    if v != int(v):
        raise ValueError(f"{field}: {s!r} is not a whole number")
    return int(v)


# ---------- dates and times

_DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d-%b-%Y", "%d %b %Y", "%d %B %Y",
                 "%d-%b-%y", "%b %d %Y", "%B %d %Y")


def parse_date(s, field="date"):
    """ISO dates (a time after them is ignored) or day-first dates: 2026-12-24, 24/12/2026, 24-Dec-2026, 24 Dec 2026.
    Blank is None. A month-first date like 12/24/2026 raises rather than being guessed."""
    if s is None:
        return None
    if isinstance(s, date):
        return s
    t = str(s).strip()
    if not t:
        return None
    m = re.match(r"^(\d{4}-\d{2}-\d{2})[T ]", t)
    if m:
        t = m.group(1)
    t2 = t.replace(",", "")
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(t2, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"{field}: {s!r} is not a date this script reads (use YYYY-MM-DD or DD/MM/YYYY)")


def parse_time(s, field="time"):
    """'06:00', '6:00', '6:00 AM', '2 PM', '14:00:00' and '1400' as (hours, minutes)."""
    t = (s or "").strip().lower().replace(".", "")
    m = re.fullmatch(r"(\d{1,2})(?::?(\d{2}))?(?::\d{2})?\s*(am|pm)?", t)
    if not m:
        raise ValueError(f"{field}: {s!r} is not a time this script reads")
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if ap:
        if not 1 <= h <= 12:
            raise ValueError(f"{field}: {s!r} is not a time this script reads")
        h = h % 12 + (12 if ap == "pm" else 0)
    if h > 24 or mi > 59 or (h == 24 and mi):
        raise ValueError(f"{field}: {s!r} is not a time this script reads")
    return h, mi


# ---------- yes and no

_YES = {"yes", "y", "true", "t", "1", "approved", "ok", "verified", "done", "available", "eligible"}
_NO = {"no", "n", "false", "f", "0", "rejected", "not approved", "unverified", "not verified", "pending",
       "not available", "ineligible"}


def yes_no(s, default=None):
    """True or False for the ways a yes/no column is written; `default` (None unless given) when it can't tell."""
    if isinstance(s, bool):
        return s
    if isinstance(s, (int, float)):
        return bool(s)
    k = key(s)
    if k in _YES:
        return True
    if k in _NO:
        return False
    return default
