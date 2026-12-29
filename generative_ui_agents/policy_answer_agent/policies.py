"""The policy library the desk answers from: six documents, one of them superseded.

Every answer quotes these sections word for word; the code checks each quote against this text before it's shown.
Figures and rules here are made up for the demo.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

TODAY = date(2026, 12, 29)
METRO = ("bengaluru", "bangalore", "mumbai", "delhi", "new delhi", "gurugram", "gurgaon", "noida", "chennai",
         "hyderabad", "kolkata", "pune")
ELSEWHERE = ("mysuru", "mysore", "coimbatore", "kochi", "jaipur", "indore", "nagpur", "lucknow", "goa", "vizag",
             "visakhapatnam", "chandigarh", "ahmedabad", "surat", "bhubaneswar")


@dataclass
class Section:
    id: str                  # e.g. "EXP-2026 §3.2"
    heading: str
    text: str
    terms: tuple[str, ...]   # what people call this when they ask about it
    depends_on: str = ""     # "city" when the answer differs by city


@dataclass
class Policy:
    code: str
    title: str
    owner: str
    effective: date
    sections: list[Section] = field(default_factory=list)
    superseded_by: str = ""


def _s(code, num, heading, text, terms, depends_on=""):
    return Section(f"{code} §{num}", heading, text, tuple(terms), depends_on)


POLICIES = {p.code: p for p in [
    Policy("EXP-2026", "Expense policy", "Finance policy team", date(2026, 4, 1), [
        _s("EXP-2026", "3.1", "Meals while travelling",
           "Meals while travelling are reimbursed up to ₹1,500 a day in metro cities (Bengaluru, Mumbai, Delhi NCR, "
           "Chennai, Hyderabad, Kolkata, Pune) and ₹1,000 a day elsewhere. Alcohol is not reimbursed.",
           ["meal", "meals", "food", "dinner", "lunch", "breakfast", "per diem", "alcohol", "drinks", "beer", "wine"], "city"),
        _s("EXP-2026", "3.2", "Hotels",
           "Hotel stays are reimbursed up to ₹7,500 a night in metro cities and ₹5,000 a night elsewhere, taxes "
           "included. A stay above the cap needs the cost-centre head's approval before booking.",
           ["hotel", "hotels", "stay", "room", "night", "nights", "accommodation", "lodging"], "city"),
        _s("EXP-2026", "4.1", "Receipts",
           "Every expense of ₹500 or more needs an itemised receipt. A missing receipt can be replaced by a signed "
           "declaration, at most twice a year.",
           ["receipt", "receipts", "bill", "bills", "invoice", "lost", "missing", "declaration"]),
        _s("EXP-2026", "4.2", "When to claim",
           "Claims must be submitted within 60 days of the expense. Claims older than 60 days are not paid.",
           ["deadline", "too late", "submit", "how long do i have", "time limit", "still claim", "days ago", "weeks ago",
            "months ago", "claim it", "old expense", "old receipt"]),
    ]),
    Policy("EXP-2024", "Expense policy (2024 edition)", "Finance policy team", date(2024, 4, 1), [
        _s("EXP-2024", "3.1", "Meals while travelling",
           "Meals while travelling are reimbursed up to ₹1,200 a day in metro cities and ₹800 a day elsewhere.",
           ["meal", "meals", "food", "dinner", "lunch"], "city"),
        _s("EXP-2024", "3.2", "Hotels", "Hotel stays are reimbursed up to ₹6,000 a night in metro cities.",
           ["hotel", "stay", "room", "night"], "city"),
        _s("EXP-2024", "4.2", "When to claim", "Claims must be submitted within 90 days of the expense.",
           ["deadline", "days", "late", "submit"]),
    ], superseded_by="EXP-2026"),
    Policy("TRV-2025", "Travel policy", "Travel desk", date(2025, 7, 1), [
        _s("TRV-2025", "2.1", "Class of travel",
           "Economy class for all flights. Premium economy is allowed for flights longer than 6 hours. Business class "
           "needs a director's approval.",
           ["flight", "flights", "fly", "business class", "premium economy", "economy", "class", "upgrade", "seat"]),
        _s("TRV-2025", "2.2", "Booking",
           "Book through the travel desk at least 7 days before travel. Bookings made later need a reason in the request.",
           ["book", "booking", "advance", "last minute", "travel desk", "ticket", "tickets"]),
        _s("TRV-2025", "2.3", "Hotels", "Hotels are capped at ₹6,000 a night in metro cities.",
           ["hotel", "hotels", "stay", "room", "night", "accommodation"], "city"),
    ]),
    Policy("WFA-2026", "Working from another location", "People team", date(2026, 1, 1), [
        _s("WFA-2026", "1.1", "Within India",
           "Employees may work from another city in India for up to 30 working days a year with their manager's approval.",
           ["work from", "another city", "hometown", "remote", "wfh", "working from", "in india", "home town"]),
        _s("WFA-2026", "1.2", "Outside India",
           "Working from outside India needs approval from the People team and Tax at least 15 days before, and is "
           "limited to 20 working days a year. Some countries are not allowed for tax reasons; the People team keeps the list.",
           ["abroad", "outside india", "overseas", "another country", "work from", "remote", "dubai", "london",
            "singapore", "usa", "us", "europe", "country", "countries"]),
    ]),
    Policy("LV-2026", "Leave policy", "People team", date(2026, 1, 1), [
        _s("LV-2026", "2.1", "Earned leave",
           "Employees earn 18 days of earned leave a year. Up to 10 unused days carry forward to the next year; the "
           "rest lapse on 31 March.",
           ["earned leave", "carry forward", "carry over", "lapse", "unused", "holidays", "vacation", "annual leave"]),
        _s("LV-2026", "2.2", "Parental leave",
           "Birth mothers get 26 weeks of paid leave. Other parents, including adoptive parents, get 6 weeks of paid "
           "leave, to be taken within 12 months of the child's arrival.",
           ["parental", "maternity", "paternity", "adoption", "adopt", "adoptive", "baby", "child", "father", "mother"]),
        _s("LV-2026", "2.3", "Sick leave",
           "Employees get 12 days of paid sick leave a year. A doctor's note is needed for more than 3 days in a row.",
           ["sick", "ill", "doctor", "medical", "unwell", "note"]),
    ]),
    Policy("IT-2026", "Acceptable use of IT", "IT security", date(2026, 2, 1), [
        _s("IT-2026", "3.1", "Personal devices",
           "Personal phones may be used for email and chat only through the company's managed app, with a screen lock "
           "and MFA. Company data must not be stored in personal cloud accounts.",
           ["phone", "personal device", "mobile", "own laptop", "personal laptop", "byod", "google drive", "dropbox",
            "personal cloud", "icloud", "email on my phone"]),
        _s("IT-2026", "3.2", "AI tools",
           "Only approved AI tools may be used with company data. Customer data must never be pasted into an "
           "unapproved tool.",
           ["ai", "chatgpt", "gpt", "ai tool", "ai tools", "copilot", "llm", "gemini", "claude", "chatbot"]),
    ]),
]}

SECTIONS = {s.id: (p, s) for p in POLICIES.values() for s in p.sections}
CURRENT = {sid: ps for sid, ps in SECTIONS.items() if not ps[0].superseded_by}

# Two current documents that disagree. The newer one is used and the owners are told.
CONFLICTS = {
    frozenset({"EXP-2026 §3.2", "TRV-2025 §2.3"}): "EXP-2026 §3.2",
}


def conflict_for(sid: str) -> tuple[str, str] | None:
    """(the section used, the one it overrides) when `sid` is part of a known conflict."""
    for pair, winner in CONFLICTS.items():
        if sid in pair:
            return winner, next(x for x in pair if x != winner)
    return None


def norm(text: str) -> str:
    """Compare quotes with spacing, quote marks and dashes evened out, nothing else."""
    t = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", t).strip().lower()


def quote_ok(sid: str, quote: str) -> bool:
    """True if `quote` is word for word in the current section `sid`, and long enough to say something."""
    if sid not in CURRENT or not quote or len(quote) > 2000:
        return False
    q = norm(quote).strip(" .")
    return len(q) >= 20 and q in norm(CURRENT[sid][1].text)


def city_kind(text: str) -> str:
    t = " " + re.sub(r"[^a-z ]", " ", text.lower()) + " "
    if any(f" {c} " in t for c in METRO) or " metro " in t or " ncr " in t:
        return "metro"
    if any(f" {c} " in t for c in ELSEWHERE) or re.search(r"\b(non[- ]?metro|elsewhere|small town|tier ?[23])\b", text.lower()):
        return "elsewhere"
    return ""
