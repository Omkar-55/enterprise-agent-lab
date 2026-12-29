#!/usr/bin/env python3
"""Bank statement analyzer for credit underwriting.

Reads a bank statement export (CSV) and computes the cash-flow facts a credit
analyst checks before a loan decision: monthly inflow/outflow, average daily
balance, recurring income, existing EMIs and other fixed obligations, cheque or
mandate bounces, cash-deposit share, unusually large credits, and FOIR
(fixed obligations to income ratio), optionally including a proposed new EMI.

Standard library only. Deterministic: the same file always gives the same output.

Usage:
  analyze_statement.py STATEMENT.csv [--proposed-emi 12000] [--policy policy.json]
                       [--format json|md]
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import statistics
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

DEFAULT_POLICY = Path(__file__).resolve().parent.parent / "assets" / "policy.json"

HEADER_ALIASES = {
    "date": ["date", "txn date", "transaction date", "value date", "tran date", "posting date"],
    "narration": ["narration", "description", "particulars", "remarks", "details", "transaction details"],
    "debit": ["debit", "withdrawal", "withdrawal amt.", "withdrawal amount", "dr", "debit amount"],
    "credit": ["credit", "deposit", "deposit amt.", "deposit amount", "cr", "credit amount"],
    "balance": ["balance", "closing balance", "running balance", "balance amount"],
}
DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d-%b-%Y", "%d %b %Y", "%d/%m/%y", "%d-%b-%y", "%d-%m-%y", "%d.%m.%Y", "%d.%m.%y"]

SALARY_RE = re.compile(r"\b(SALARY|SAL\b|PAYROLL|SAL CREDIT|SAL FOR)", re.I)
OBLIGATION_RE = re.compile(r"\b(EMI|NACH|ECS|ACH[ -]?D|LOAN|SI[- ]|MANDATE|AUTOPAY|RENT)\b", re.I)
BOUNCE_RE = re.compile(r"(RETURN|RTN|BOUNCE|INSUFF|DISHONOU?R|CHQ RET|UNPAID)", re.I)
BOUNCE_CHARGE_RE = re.compile(r"(RTN CHG|RETURN CHARGE|BOUNCE CHG|BOUNCE CHARGE|PENAL)", re.I)
CASH_DEP_RE = re.compile(r"(CASH DEP|CASH DEPOSIT|BY CASH|CDM)", re.I)
SELF_TRANSFER_RE = re.compile(r"\b(SELF|OWN A/?C|SWEEP)\b", re.I)
INVESTMENT_RE = re.compile(r"\b(SIP|MUTUAL FUND|MF |PPF|RD INSTAL|INVEST)", re.I)
RENT_RE = re.compile(r"\bRENT\b", re.I)


def obligation_type(narration: str) -> str:
    if RENT_RE.search(narration):
        return "rent"
    if re.search(r"\b(EMI|LOAN|NACH|ACH|ECS|MANDATE)\b", narration, re.I):
        return "emi"
    return "other"


class StatementError(ValueError):
    pass


def _norm(h: str) -> str:
    return re.sub(r"\s+", " ", (h or "").strip().lower())


def _map_headers(fieldnames):
    mapping = {}
    normed = {_norm(f): f for f in fieldnames or []}
    for key, aliases in HEADER_ALIASES.items():
        for a in aliases:
            if a in normed:
                mapping[key] = normed[a]
                break
    missing = [k for k in ("date", "narration", "debit", "credit") if k not in mapping]
    if missing:
        raise StatementError(
            f"Could not find column(s) {missing}. Found headers: {fieldnames}. "
            "Expected something like: date, narration, debit, credit, balance."
        )
    return mapping


def _amount(v) -> float:
    s = str(v or "").replace(",", "").replace("₹", "").replace("INR", "").strip()
    if s in ("", "-", "--"):
        return 0.0
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        x = float(s)
    except ValueError as e:
        raise StatementError(f"Not a number: {v!r}") from e
    return -x if neg else x


def _date(v) -> date:
    s = str(v or "").strip()
    for fmt in DATE_FORMATS:
        try:
            d = datetime.strptime(s, fmt).date()
        except ValueError:
            continue
        if d.year < 1900:  # a two-digit year read by a four-digit format: try the two-digit one
            continue
        return d
    raise StatementError(f"Unrecognised date: {v!r}. Supported: {DATE_FORMATS}")


def counterparty(narration: str) -> str:
    """Rough counterparty key: drop rails prefixes, refs, digits and month words."""
    s = narration.upper()
    s = re.sub(r"^(ACH D|ACH C|NEFT|IMPS|RTGS|UPI|ACH|NACH|ECS|POS|ATM|BIL|INB|MB|SI)[-/ :]*", "", s)
    s = re.sub(r"\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\b", " ", s)
    s = re.sub(r"[0-9]+", " ", s)
    s = re.sub(r"[^A-Z ]+", " ", s)
    s = re.sub(r"\b(SALARY|SAL|CREDIT|FOR|THE|REF|TXN|EMI|PAYMENT|PMT|DR|CR)\b", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:40] or narration.upper()[:40]


def _find_header(lines):
    """Banks put account details above the table. The header is the first line in the first 30 that names a date
    column, a narration column and a debit or credit column."""
    for i, line in enumerate(lines[:30]):
        cells = {_norm(c) for c in next(csv.reader([line]), [])}
        if all(any(a in cells for a in HEADER_ALIASES[k]) for k in ("date", "narration")) and \
                any(a in cells for k in ("debit", "credit") for a in HEADER_ALIASES[k]):
            return i
    return 0


SKIPPED = []
SUMMARY_RE = re.compile(r"\b(opening balance|closing balance|total (debits?|credits?|withdrawals?|deposits?)|statement summary|summary)\b")


def load_statement(path: Path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        lines = f.read().splitlines()
    start = _find_header(lines)
    with io.StringIO("\n".join(lines[start:])) as f:
        reader = csv.DictReader(f)
        m = _map_headers(reader.fieldnames)
        rows = []
        in_summary = False
        for i, r in enumerate(reader, start=start + 2):
            if not any((v or "").strip() for v in r.values() if isinstance(v, str)):
                continue
            if in_summary:
                SKIPPED.append(f"row {i}: summary block")
                continue
            # lines that are not transactions (End of statement, Page 1 of 2): no readable date and no amount.
            # A totals block (Opening Balance, Total Debits, Statement Summary) ends the table: it and what follows are skipped.
            try:
                _date(r[m["date"]])
            except StatementError:
                text = " ".join((v or "") for v in r.values() if isinstance(v, str)).lower()
                if SUMMARY_RE.search(text):
                    in_summary = True
                    SKIPPED.append(f"row {i}: start of a summary block ({text.strip()[:50]})")
                    continue
                amounts = [(r.get(m[k]) or "").strip() for k in ("debit", "credit")]
                if not any(re.fullmatch(r"[\d,().\-]+", a) for a in amounts if a):
                    SKIPPED.append(f"row {i}: {(r[m['date']] or '').strip() or (r[m['narration']] or '').strip()}"[:80])
                    continue
            try:
                rows.append({
                    "date": _date(r[m["date"]]),
                    "narration": (r[m["narration"]] or "").strip(),
                    "debit": abs(_amount(r[m["debit"]])),
                    "credit": abs(_amount(r[m["credit"]])),
                    "balance": _amount(r[m["balance"]]) if "balance" in m and (r[m["balance"]] or "").strip() else None,
                })
            except StatementError as e:
                raise StatementError(f"Row {i}: {e}") from e
    if not rows:
        raise StatementError("Statement has no transactions.")
    rows.sort(key=lambda x: x["date"])  # stable: keeps bank order within a day
    # Fill running balance if the export has none (assume opening balance 0).
    if any(r["balance"] is None for r in rows):
        bal = 0.0
        for r in rows:
            bal += r["credit"] - r["debit"]
            r["balance"] = round(bal, 2)
    return rows


def _month(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _cv(xs):
    if len(xs) < 2:
        return 0.0
    mean = statistics.mean(xs)
    return statistics.pstdev(xs) / mean if mean else 0.0


def daily_balances(rows):
    """End-of-day balance for every calendar day in the statement period."""
    eod = {}
    for r in rows:
        eod[r["date"]] = r["balance"]
    out, d, last = {}, rows[0]["date"], None
    while d <= rows[-1]["date"]:
        if d in eod:
            last = eod[d]
        out[d] = last
        d += timedelta(days=1)
    return out


def recurring(rows, kind, min_months, cv_max, keyword_re=None):
    """Find recurring credits or debits from the same counterparty across months."""
    groups = defaultdict(list)
    for r in rows:
        amt = r[kind]
        if amt <= 0 or (kind == "credit" and BOUNCE_RE.search(r["narration"])):
            continue
        if SELF_TRANSFER_RE.search(r["narration"]):
            continue
        if kind == "debit" and (INVESTMENT_RE.search(r["narration"]) or BOUNCE_CHARGE_RE.search(r["narration"])):
            continue  # investments are discretionary; bounce charges are flagged separately
        if kind == "credit" and CASH_DEP_RE.search(r["narration"]):
            continue  # cash income is not counted towards eligibility; flagged separately
        groups[counterparty(r["narration"])].append(r)
    found = []
    for cp, items in groups.items():
        by_month = defaultdict(float)
        for it in items:
            by_month[_month(it["date"])] += it[kind]
        months = sorted(by_month)
        amounts = [by_month[m] for m in months]
        keyword_hit = bool(keyword_re and any(keyword_re.search(i["narration"]) for i in items))
        if len(months) >= min_months and _cv(amounts) <= cv_max:
            reason = "keyword+recurring" if keyword_hit else "recurring"
        elif keyword_hit and len(months) >= max(2, min_months - 1) and _cv(amounts) <= cv_max * 2:
            reason = "keyword"
        else:
            continue
        found.append({
            "counterparty": cp,
            "months_seen": len(months),
            "monthly_amount": round(statistics.median(amounts), 2),
            "amount_cv": round(_cv(amounts), 3),
            "detected_by": reason,
            "sample_narration": items[0]["narration"],
        })
    found.sort(key=lambda x: -x["monthly_amount"])
    return found


def analyze(rows, policy, proposed_emi=0.0):
    months = sorted({_month(r["date"]) for r in rows})
    dbal = daily_balances(rows)

    monthly = []
    for m in months:
        mr = [r for r in rows if _month(r["date"]) == m]
        days = [v for d, v in dbal.items() if _month(d) == m and v is not None]
        monthly.append({
            "month": m,
            "credits": round(sum(r["credit"] for r in mr), 2),
            "debits": round(sum(r["debit"] for r in mr), 2),
            "net": round(sum(r["credit"] - r["debit"] for r in mr), 2),
            "closing_balance": mr[-1]["balance"],
            "avg_daily_balance": round(statistics.mean(days), 2) if days else None,
            "min_balance": round(min(days), 2) if days else None,
        })

    income = recurring(rows, "credit", policy["income_recurrence_min_months"],
                       policy["income_amount_cv_max"], SALARY_RE)
    obligations = recurring(rows, "debit", policy["obligation_recurrence_min_months"],
                            policy["obligation_amount_cv_max"], OBLIGATION_RE)
    # Only count debits that look like fixed obligations (EMI/NACH/rent) or are
    # strictly recurring; this keeps utility bills of varying size out.
    obligations = [o for o in obligations if OBLIGATION_RE.search(o["sample_narration"]) or o["detected_by"] != "keyword"]
    for o in obligations:
        o["type"] = obligation_type(o["sample_narration"])
    counted = set(policy.get("foir_includes", ["emi", "rent"]))

    bounce_rows = [r for r in rows if BOUNCE_RE.search(r["narration"]) and not BOUNCE_CHARGE_RE.search(r["narration"])]
    bounce_charge_rows = [r for r in rows if BOUNCE_CHARGE_RE.search(r["narration"])]
    total_credits = sum(r["credit"] for r in rows)
    cash_credits = sum(r["credit"] for r in rows if CASH_DEP_RE.search(r["narration"]))
    credit_amounts = [r["credit"] for r in rows if r["credit"] > 0]
    med_credit = statistics.median(credit_amounts) if credit_amounts else 0.0
    income_cps = {i["counterparty"] for i in income}
    large_credits = [
        {"date": r["date"].isoformat(), "amount": r["credit"], "narration": r["narration"]}
        for r in rows
        if r["credit"] > policy["large_credit_multiple_of_median"] * med_credit
        and counterparty(r["narration"]) not in income_cps
        and med_credit > 0
    ]

    monthly_income = round(sum(i["monthly_amount"] for i in income), 2)
    monthly_obligations = round(sum(o["monthly_amount"] for o in obligations if o["type"] in counted), 2)
    foir = round(monthly_obligations / monthly_income, 3) if monthly_income else None
    foir_with = round((monthly_obligations + proposed_emi) / monthly_income, 3) if monthly_income and proposed_emi else None
    max_emi = round(max(0.0, policy["max_foir_with_proposed"] * monthly_income - monthly_obligations), 2) if monthly_income else 0.0
    abbs = [m["avg_daily_balance"] for m in monthly if m["avg_daily_balance"] is not None]
    abb = round(statistics.mean(abbs), 2) if abbs else 0.0
    neg_days = sum(1 for v in dbal.values() if v is not None and v < 0)

    flags = []

    def flag(code, severity, detail):
        flags.append({"code": code, "severity": severity, "detail": detail})

    if len(months) < policy["min_months_for_decision"]:
        flag("SHORT_HISTORY", "high", f"Only {len(months)} month(s) of data; policy needs {policy['min_months_for_decision']}.")
    if not income:
        flag("NO_RECURRING_INCOME", "high", "No salary or recurring business inflow found; verify income another way.")
    if foir is not None and foir > policy["max_foir"]:
        flag("HIGH_FOIR", "high", f"Existing FOIR {foir:.1%} is above the {policy['max_foir']:.0%} limit.")
    if foir_with is not None and foir_with > policy["max_foir_with_proposed"]:
        flag("HIGH_FOIR_WITH_PROPOSED", "high", f"FOIR with the proposed EMI is {foir_with:.1%}, above {policy['max_foir_with_proposed']:.0%}.")
    if proposed_emi and abb < policy["min_abb_to_emi_cover"] * proposed_emi:
        flag("LOW_BALANCE_COVER", "medium", f"Average balance {abb:,.0f} is under {policy['min_abb_to_emi_cover']}x the proposed EMI.")
    if len(bounce_rows) > policy["max_bounces_6m"]:
        flag("BOUNCES", "high", f"{len(bounce_rows)} returned cheque/mandate entries.")
    elif bounce_rows:
        flag("BOUNCES", "medium", f"{len(bounce_rows)} returned cheque/mandate entry.")
    if total_credits and cash_credits / total_credits > policy["max_cash_deposit_share"]:
        flag("HIGH_CASH_DEPOSITS", "medium", f"Cash deposits are {cash_credits / total_credits:.0%} of all credits.")
    if large_credits:
        flag("LARGE_UNEXPLAINED_CREDITS", "medium", f"{len(large_credits)} credit(s) over {policy['large_credit_multiple_of_median']}x the median credit; ask for the source.")
    if neg_days:
        flag("NEGATIVE_BALANCE", "medium", f"Balance was below zero on {neg_days} day(s).")

    highs = sum(1 for f in flags if f["severity"] == "high")
    meds = sum(1 for f in flags if f["severity"] == "medium")
    recommendation = "refer_to_credit_officer" if highs else ("approve_with_conditions" if meds else "within_policy")

    return {
        "period": {"from": rows[0]["date"].isoformat(), "to": rows[-1]["date"].isoformat(), "months": len(months)},
        "transactions": len(rows),
        "monthly": monthly,
        "average_daily_balance": abb,
        "recurring_income": income,
        "fixed_obligations": obligations,
        "monthly_income_estimate": monthly_income,
        "monthly_obligations": monthly_obligations,
        "proposed_emi": proposed_emi or None,
        "foir": foir,
        "foir_with_proposed_emi": foir_with,
        "max_eligible_new_emi": max_emi,
        "bounces": [{"date": r["date"].isoformat(), "narration": r["narration"], "amount": r["debit"] or r["credit"]} for r in bounce_rows],
        "bounce_charges": len(bounce_charge_rows),
        "cash_deposit_share": round(cash_credits / total_credits, 3) if total_credits else 0.0,
        "large_unexplained_credits": large_credits,
        "negative_balance_days": neg_days,
        "flags": flags,
        "recommendation": recommendation,
        "note": "Screening aid only. A credit officer makes the decision; check flagged items against documents.",
    }


def to_markdown(res, currency="INR") -> str:
    def money(x):
        return "n/a" if x is None else f"{currency} {x:,.0f}"

    def pct(x):
        return "n/a" if x is None else f"{x:.1%}"

    L = [f"# Bank statement underwriting summary",
         "",
         f"**Period:** {res['period']['from']} to {res['period']['to']} ({res['period']['months']} months, {res['transactions']} transactions)",
         f"**Recommendation:** `{res['recommendation']}`",
         "",
         "| Metric | Value |", "|---|---|",
         f"| Monthly income (recurring) | {money(res['monthly_income_estimate'])} |",
         f"| Monthly fixed obligations | {money(res['monthly_obligations'])} |",
         f"| FOIR (existing) | {pct(res['foir'])} |",
         f"| FOIR with proposed EMI | {pct(res['foir_with_proposed_emi'])} |",
         f"| Max new EMI within policy | {money(res['max_eligible_new_emi'])} |",
         f"| Average daily balance | {money(res['average_daily_balance'])} |",
         f"| Bounces | {len(res['bounces'])} |",
         f"| Cash deposit share | {pct(res['cash_deposit_share'])} |",
         "", "## Flags", ""]
    if res["flags"]:
        L += [f"- **{f['severity'].upper()}** `{f['code']}`: {f['detail']}" for f in res["flags"]]
    else:
        L.append("- None")
    L += ["", "## Monthly cash flow", "", "| Month | Credits | Debits | Net | Avg daily balance |", "|---|---|---|---|---|"]
    L += [f"| {m['month']} | {m['credits']:,.0f} | {m['debits']:,.0f} | {m['net']:,.0f} | {m['avg_daily_balance']:,.0f} |" for m in res["monthly"]]
    L += ["", "## Recurring income", ""]
    L += [f"- {i['counterparty']}: {money(i['monthly_amount'])}/month, seen {i['months_seen']} months ({i['detected_by']})" for i in res["recurring_income"]] or ["- None found"]
    L += ["", "## Fixed obligations", ""]
    L += [f"- {o['counterparty']} ({o['type']}): {money(o['monthly_amount'])}/month, seen {o['months_seen']} months" for o in res["fixed_obligations"]] or ["- None found"]
    L += ["", f"_{res['note']}_", ""]
    return "\n".join(L)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("statement", type=Path)
    p.add_argument("--proposed-emi", type=float, default=0.0)
    p.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    try:
        policy = json.loads(a.policy.read_text())
        res = analyze(load_statement(a.statement), policy, a.proposed_emi)
        if SKIPPED:
            res["skipped_lines"] = list(SKIPPED)
    except (StatementError, FileNotFoundError, json.JSONDecodeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res, policy.get("currency", "INR")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
