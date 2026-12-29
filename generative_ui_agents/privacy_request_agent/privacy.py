"""Rules for a data subject request: who asked, what was found where, and what happens to each record.

Everything here is plain code: the deadline, identity, the action on each record, and redaction.
The data, people and systems are invented. Nothing is deleted or sent.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

TODAY = date(2026, 12, 29)  # the demo's fixed "today", so the deadlines read the same every run
DAYS_TO_RESPOND = 30        # a common legal window; local law may differ, and an extension is a separate decision


@dataclass
class Record:
    system: str
    summary: str
    when: str
    text: str = ""            # free text that may mention other people (support tickets, call notes)
    retention: str = ""       # a legal reason the record must be kept, if any
    legal_hold: str = ""      # an open dispute or investigation that freezes the record


@dataclass
class Request:
    id: str
    kind: str                  # access | deletion
    name: str
    sent_from: str             # the address the request came from
    account_email: str         # the address on the customer's account
    phone: str
    received: date
    records: list[Record] = field(default_factory=list)

    @property
    def due(self) -> date:
        return self.received + timedelta(days=DAYS_TO_RESPOND)

    @property
    def days_left(self) -> int:
        return (self.due - TODAY).days

    @property
    def address_matches(self) -> bool:
        return self.sent_from.lower() == self.account_email.lower()


SYSTEMS = ["Customer profile (CRM)", "Orders and invoices", "Support tickets", "Marketing email", "App analytics",
           "Call recordings"]

# Other people who appear in free text: their data is not the requester's to receive.
OTHER_PEOPLE = ["Rahul Verma", "Sunita Iyer", "Kiran Shah"]

REQUESTS = {
    "R-1042": Request(
        "R-1042", "access", "Priya Raman", "priya.raman@example.com", "priya.raman@example.com", "+91 98450 11223",
        date(2026, 12, 10), [
            Record("Customer profile (CRM)", "Name, email, phone, delivery address", "since 2023"),
            Record("Orders and invoices", "14 orders, invoices with billing address", "2023-2026",
                   retention="Invoices are kept 8 years for tax"),
            Record("Support tickets", "Ticket #5521: late delivery", "2026-11-03",
                   text="Customer Priya Raman called about order 88213. The courier left it with her neighbour Rahul Verma "
                        "(rahul.v@example.org, +91 99001 22334). Priya asked us to call back on +91 98450 11223."),
            Record("Support tickets", "Ticket #5790: refund for a damaged kettle", "2026-12-01",
                   text="Refund approved by Sunita Iyer (team lead). Customer confirmed the refund at priya.raman@example.com."),
            Record("Marketing email", "Subscribed to the weekly offers email", "since 2024"),
            Record("App analytics", "1,240 app events under her customer id", "last 13 months"),
        ]),
    "R-1043": Request(
        "R-1043", "deletion", "Arjun Mehta", "arjun.m@example.net", "arjun.m@example.net", "+91 90080 44556",
        date(2026, 12, 2), [
            Record("Customer profile (CRM)", "Name, email, phone, two addresses", "since 2022"),
            Record("Orders and invoices", "6 orders and invoices", "2022-2025", retention="Invoices are kept 8 years for tax"),
            Record("Support tickets", "Ticket #4410: chargeback on order 77102", "2026-10-14",
                   text="Customer disputes the charge with his bank. Kiran Shah from payments is handling the chargeback.",
                   legal_hold="Open chargeback dispute on order 77102"),
            Record("Marketing email", "Subscribed to offers email", "since 2022"),
            Record("App analytics", "310 app events under his customer id", "last 13 months"),
            Record("Call recordings", "2 recordings", "2026-10", retention="Deleted automatically after 90 days"),
        ]),
    "R-1044": Request(
        "R-1044", "access", "Neha Kapoor", "neha.k.1990@freemail.example", "neha.kapoor@example.com", "+91 97400 55667",
        date(2026, 12, 21), [
            Record("Customer profile (CRM)", "Name, email, phone, delivery address", "since 2025"),
            Record("Orders and invoices", "3 orders", "2025-2026", retention="Invoices are kept 8 years for tax"),
            Record("Support tickets", "Ticket #5702: wrong size", "2026-11-20",
                   text="Customer Neha Kapoor asked to exchange a shirt; replacement sent to her office address."),
        ]),
}

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"\+?\d[\d ]{8,}\d")


def redact(text: str, r: Request) -> tuple[str, list[str]]:
    """Removes other people's names, emails and phone numbers; keeps the requester's own."""
    found: list[str] = []
    out = text
    for name in OTHER_PEOPLE:
        if name in out:
            found.append(f"a name ({name.split()[0]}…)")
            out = out.replace(name, "[another person]")
    for m in sorted(set(EMAIL.findall(out)), key=len, reverse=True):
        if m.lower() != r.account_email.lower():
            found.append("an email address")
            out = out.replace(m, "[email removed]")
    for m in sorted(set(PHONE.findall(out)), key=len, reverse=True):
        if re.sub(r"\D", "", m) != re.sub(r"\D", "", r.phone):
            found.append("a phone number")
            out = out.replace(m, "[phone removed]")
    return out, found


def action(rec: Record, r: Request) -> tuple[str, str]:
    """What happens to one record, and why."""
    if r.kind == "access":
        return ("Include, redacted", "it mentions other people") if redact(rec.text, r)[1] else ("Include", "")
    if rec.legal_hold:
        return "Keep (legal hold)", rec.legal_hold + "; delete once it closes"
    if rec.system == "Marketing email":
        return "Delete, keep on suppression list", "so the address isn't added back by a later import"
    if rec.retention.startswith("Deleted automatically"):
        return "Let expire", rec.retention
    if rec.retention:
        return "Keep, restrict use", rec.retention + "; used for nothing else"
    return "Delete", ""


def plan(r: Request) -> list[dict]:
    return [{"system": rec.system, "record": rec.summary, "when": rec.when, "action": action(rec, r)[0],
             "why": action(rec, r)[1]} for rec in r.records]
