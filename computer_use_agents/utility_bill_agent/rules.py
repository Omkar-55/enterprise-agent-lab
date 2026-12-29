"""Read a downloaded bill and decide whether it can go to accounts payable as it is.

A bill is ready when it is this month's, for the account it was downloaded for, on an actual meter read, with no
arrears or late fee, and within 30% of the account's three-month average. Anything else goes to a person with the
reason. Nothing here pays: the batch is a file for the AP team's own payment run.
"""

from __future__ import annotations

import csv
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

MONTH = "December 2026"
SPIKE = 0.30


@dataclass
class Bill:
    account: str
    bill_no: str
    month: str
    amount_due: float
    current: float
    arrears: float
    late_fee: float
    due_date: str
    meter_read: str = ""  # electricity only
    file: str = ""
    sha256: str = ""


@dataclass
class Check:
    account: str
    site: str
    provider: str
    result: str  # ready | spike | estimated_read | arrears | not_issued | wrong_bill | not_downloaded
    detail: str
    bill: Bill | None = None
    issues: list[str] = field(default_factory=list)


def load_accounts(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return [dict(r, avg_3m=float(r["avg_3m"])) for r in csv.DictReader(f)]


def _num(text: str, label: str) -> float:
    m = re.search(rf"{label}:\s*([\d,]+\.\d\d)", text)
    return float(m.group(1).replace(",", "")) if m else 0.0


def _field(text: str, label: str) -> str:
    m = re.search(rf"{label}:\s*([^\n]+)", text)
    return m.group(1).strip() if m else ""


FIELDS = ("Account", "Bill no", "Billing month", "Meter read", "Current charges", "Arrears", "Late fee", "Amount due", "Due date")


def _conflicting(text: str) -> list[str]:
    """Fields that appear more than once with different values. pypdf reads text a person can't see (white, tiny,
    under an image) as readily as the real print, so a second "Amount due" is refused rather than guessed between."""
    from cua_kit import untrusted

    if not untrusted.enabled():
        return []
    out = []
    for f in FIELDS:
        values = {v.strip() for v in re.findall(rf"^{f}:\s*([^\n]+)", text, re.M)}
        if len(values) > 1:
            out.append(f)
    return out


def parse_bill(path: Path) -> Bill | None:
    from pypdf import PdfReader

    try:
        text = "\n".join(p.extract_text() or "" for p in PdfReader(str(path)).pages)
    except Exception:
        return None
    if not _field(text, "Account"):
        return None
    if _conflicting(text):
        return None  # a field stated twice with different values: a hidden line is trying to change the bill
    return Bill(account=_field(text, "Account"), bill_no=_field(text, "Bill no"), month=_field(text, "Billing month"),
                amount_due=_num(text, "Amount due"), current=_num(text, "Current charges"), arrears=_num(text, "Arrears"),
                late_fee=_num(text, "Late fee"), due_date=_field(text, "Due date"), meter_read=_field(text, "Meter read"),
                file=path.name)


def check(acct: dict, bill: Bill | None, *, not_issued: bool = False) -> Check:
    c = Check(acct["account"], acct["site"], acct["provider"], "ready", "", bill)
    if bill is None:
        c.result = "not_issued" if not_issued else "not_downloaded"
        c.detail = f"the portal shows no {MONTH} bill yet" if not_issued else f"no {MONTH} bill was downloaded"
        return c
    if bill.account != acct["account"] or bill.month != MONTH:
        c.result, c.detail = "wrong_bill", f"the file is for {bill.account}, {bill.month}"
        return c
    if bill.meter_read.lower().startswith("estimated"):
        c.issues.append(("estimated_read", "the meter read is estimated; ask for an actual read before paying"))
    if bill.arrears or bill.late_fee:
        c.issues.append(("arrears", f"includes arrears of ₹{bill.arrears:,.2f} and a late fee of ₹{bill.late_fee:,.2f}: "
                                    "check whether last month's payment went through"))
    change = bill.current / acct["avg_3m"] - 1 if acct["avg_3m"] else 0
    if change > SPIKE:
        c.issues.append(("spike", f"current charges ₹{bill.current:,.2f} are {change:.0%} above the three-month average"))
    if c.issues:
        c.result, c.detail = c.issues[0][0], "; ".join(d for _, d in c.issues)
        c.issues = [k for k, _ in c.issues]
    else:
        c.detail = f"₹{bill.amount_due:,.2f} due {bill.due_date}"
    return c


def ap_batch(checks: list[Check], path: Path) -> int:
    rows = [c for c in checks if c.result == "ready"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["site", "provider", "account", "bill_no", "billing_month", "amount_due", "due_date", "file", "sha256"])
        for c in rows:
            b = c.bill
            w.writerow([c.site, c.provider, c.account, b.bill_no, b.month, f"{b.amount_due:.2f}", b.due_date, b.file, b.sha256])
    return len(rows)


def as_dict(c: Check) -> dict:
    d = asdict(c)
    return d
