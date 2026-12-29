#!/usr/bin/env python3
"""Contract obligations calendar with evidence checks.

Takes the structured extraction an agent produced from contracts (see
references/extraction_schema.md), checks it, and turns it into dates people act
on: when non-renewal notice must be sent, which contracts will auto-renew if
nobody acts, upcoming price escalations and fee revisions, and recurring
deliverables (reports, certificates). Every key field must carry a quote, and
with --contracts-dir each quote is checked against the contract text, so a
value the model made up shows as unsupported.

Standard library only.

Usage:
  obligations.py extractions.json --as-of 2026-12-29 [--horizon-days 120]
                 [--contracts-dir DIR] [--format json|md]
"""
from __future__ import annotations

import argparse
import calendar
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

KEY_FIELDS = ["end_date", "auto_renew", "non_renewal_notice_days", "termination_convenience_notice_days", "payment_terms_days"]


DAY_FIELDS = ["non_renewal_notice_days", "termination_convenience_notice_days", "payment_terms_days"]
_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                     "fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if w != "_"}


def numbers_in(quote: str):
    """Numbers a quote states, with the unit after each: [(30, 'day'), (3, 'month')]. Reads digits and words up to 199."""
    q = norm(quote).replace("-", " ")
    toks = re.findall(r"\d+|[a-z]+", q)
    out, i = [], 0
    while i < len(toks):
        t, n = toks[i], None
        if t.isdigit():
            n, i = int(t), i + 1
        elif t in _TENS or t in _UNITS or t == "hundred":
            n, j = 0, i
            if toks[j] == "one" and j + 1 < len(toks) and toks[j + 1] == "hundred":
                n, j = 100, j + 2
            elif toks[j] == "hundred":
                n, j = 100, j + 1
            if j < len(toks) and toks[j] == "and":
                j += 1
            if j < len(toks) and toks[j] in _TENS:
                n, j = n + _TENS[toks[j]], j + 1
            if j < len(toks) and toks[j] in _UNITS:
                n, j = n + _UNITS[toks[j]], j + 1
            if j == i:
                i += 1
                continue
            i = j
        else:
            i += 1
            continue
        unit = next((u for u in toks[i:i + 3] if u.rstrip("s") in ("day", "week", "month", "year", "hour")), "")
        out.append((n, unit.rstrip("s")))
    return out


def norm(text: str) -> str:
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", text).strip().lower()


def add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def next_dates(when: dict, as_of: date, until: date):
    """Dates on or after as_of and up to until for a recurrence; [] for events or unknown."""
    out = []
    if not isinstance(when, dict):
        return out
    if "date" in when:
        d = date.fromisoformat(when["date"])
        return [d] if as_of <= d <= until else []
    rec = when.get("recurrence")
    if rec == "monthly":
        d = date(as_of.year, as_of.month, 1)
        while d <= until:
            day = min(when["day"], calendar.monthrange(d.year, d.month)[1])
            cand = date(d.year, d.month, day)
            if as_of <= cand <= until:
                out.append(cand)
            d = add_months(d, 1)
    elif rec == "annual":
        for y in range(as_of.year, until.year + 1):
            cand = date(y, when["month"], min(when["day"], calendar.monthrange(y, when["month"])[1]))
            if as_of <= cand <= until:
                out.append(cand)
    elif rec == "quarterly":
        for y in range(as_of.year, until.year + 1):
            for md in when.get("dates", []):
                m, dd = (int(x) for x in md.split("-"))
                cand = date(y, m, dd)
                if as_of <= cand <= until:
                    out.append(cand)
    return sorted(out)


def check_contract(c, as_of, horizon, contracts_dir):
    issues, events = [], []
    cid = c.get("contract_id", "?")

    def issue(sev, msg):
        issues.append({"contract_id": cid, "severity": sev, "message": msg})

    def event(d, kind, what, action, urgent=False):
        events.append({"date": d.isoformat(), "contract_id": cid, "counterparty": c.get("counterparty"),
                       "kind": kind, "what": what, "action": action, "urgent": urgent})

    # --- evidence ---
    text = None
    if contracts_dir and c.get("file"):
        p = Path(contracts_dir) / c["file"]
        if p.exists():
            text = norm(p.read_text(encoding="utf-8"))
        else:
            issue("high", f"contract file not found: {c['file']}")
    evidence = c.get("evidence") or {}
    for f in KEY_FIELDS:
        if c.get(f) is not None and f not in evidence:
            issue("high", f"{f} has a value but no supporting quote")
    quotes = [(f"evidence.{k}", v) for k, v in evidence.items()]
    for group in ("price_changes", "slas", "obligations"):
        for i, item in enumerate(c.get(group) or []):
            if not item.get("quote"):
                issue("medium", f"{group}[{i}] has no supporting quote")
            else:
                quotes.append((f"{group}[{i}]", item["quote"]))
    unsupported = []
    if text is not None:
        for where, q in quotes:
            if norm(q) not in text:
                unsupported.append(where)
                issue("high", f"quote for {where} is not in the contract text: \"{q[:70]}\"")

    # --- does the quote say what the field says? ---
    for f in DAY_FIELDS:
        v, q = c.get(f), evidence.get(f)
        if v is None or not q or f"evidence.{f}" in unsupported:
            continue
        if not isinstance(v, int) or isinstance(v, bool):
            issue("high", f"{f} should be a whole number of days, got {v!r}")
            continue
        nums = numbers_in(q)
        days = {n for n, u in nums if u in ("day", "")}
        other = [(n, u) for n, u in nums if u in ("week", "month", "year")]
        if v in days:
            continue
        if other:
            n, u = other[0]
            issue("high", f"{f} is {v} days but the quote gives {n} {u}{'s' if n != 1 else ''}; "
                          f"confirm how the contract counts it before relying on the date")
        elif days:
            issue("high", f"quote for {f} says {sorted(days)[0]} days but the field says {v}")
        else:
            issue("medium", f"{f} is {v} but the quote states no number to check it against")
        unsupported.append(f"evidence.{f}")
    ar = c.get("auto_renew")
    if ar is not None and not isinstance(ar, bool):
        issue("high", f"auto_renew should be true or false, got {ar!r}; planned as auto-renewing until fixed")
        c = dict(c, auto_renew=str(ar).strip().lower() not in ("false", "no", "n", "0", ""))

    # --- dates ---
    try:
        end = date.fromisoformat(c["end_date"]) if c.get("end_date") else None
    except ValueError:
        issue("high", f"end_date is not a date: {c.get('end_date')!r}")
        end = None
    until = as_of + timedelta(days=horizon)
    if end is None:
        issue("high", "no end date; cannot plan renewal")
    elif c.get("auto_renew"):
        notice = c.get("non_renewal_notice_days")
        term = c.get("renewal_term_months") or 12
        if notice is None:
            issue("high", "auto-renews but notice period is missing")
        else:
            cur_end = end
            while cur_end - timedelta(days=notice) < as_of:  # deadline already passed: roll forward
                missed = cur_end - timedelta(days=notice)
                if cur_end >= as_of:
                    renew_on = cur_end + timedelta(days=1)
                    event(renew_on, "auto_renewal_locked",
                          f"Renews automatically for {term} months; the notice deadline was {missed.isoformat()}",
                          "Notice can no longer be given under the contract. If you want out, ask the counterparty for a "
                          "negotiated exit before this date; otherwise budget for the renewal.", urgent=True)
                cur_end = add_months(cur_end + timedelta(days=1), term) - timedelta(days=1)
            deadline = cur_end - timedelta(days=notice)
            if deadline <= until:
                event(deadline, "renewal_decision", f"Last day to send non-renewal notice (term ends {cur_end.isoformat()})",
                      "Decide renew, renegotiate or exit; send written notice by this date if not renewing.",
                      urgent=(deadline - as_of).days <= 30)
    else:
        if as_of <= end <= until:
            event(end, "expiry", "Contract ends (no auto-renewal)", "Renew, re-tender or let it end; plan the handover.",
                  urgent=(end - as_of).days <= 30)
    for pc in c.get("price_changes") or []:
        for d in next_dates(pc.get("when"), as_of, until):
            pct = f" {pc['pct']}%" if pc.get("pct") is not None else ""
            event(d, "price_change", f"{pc.get('type', 'price change').capitalize()}{pct}",
                  "Check the new rate on the next invoice and update the budget.")
    for ob in c.get("obligations") or []:
        for d in next_dates(ob.get("when"), as_of, until):
            who = "We owe" if ob.get("party") == "us" else f"{c.get('counterparty')} owes"
            event(d, "deliverable", f"{who}: {ob['what']}",
                  "Chase if not received by this date." if ob.get("party") != "us" else "Make sure it is done.")
    return issues, events, unsupported


def build(extractions, as_of, horizon, contracts_dir=None):
    all_issues, all_events, register = [], [], []
    for c in extractions:
        issues, events, unsupported = check_contract(c, as_of, horizon, contracts_dir)
        all_issues += issues
        all_events += events
        register.append({
            "contract_id": c.get("contract_id"), "counterparty": c.get("counterparty"), "type": c.get("contract_type"),
            "end_date": c.get("end_date"), "auto_renew": c.get("auto_renew"),
            "notice_days": c.get("non_renewal_notice_days") or c.get("termination_convenience_notice_days"),
            "payment_terms_days": c.get("payment_terms_days"), "slas": len(c.get("slas") or []),
            "unsupported_fields": unsupported,
        })
    all_events.sort(key=lambda e: (e["date"], e["contract_id"]))
    sev = {"high": 0, "medium": 1, "low": 2}
    all_issues.sort(key=lambda i: (sev[i["severity"]], i["contract_id"]))
    return {"as_of": as_of.isoformat(), "horizon_days": horizon, "register": register,
            "calendar": all_events, "urgent": [e for e in all_events if e["urgent"]], "issues": all_issues}


def to_markdown(res):
    L = [f"# Contract obligations, as of {res['as_of']} (next {res['horizon_days']} days)", ""]
    if res["urgent"]:
        L += ["**Act now:**", ""] + [f"- {e['date']} {e['contract_id']} {e['counterparty']}: {e['what']}. {e['action']}" for e in res["urgent"]] + [""]
    L += ["## Calendar", "", "| Date | Contract | Counterparty | What | Action |", "|---|---|---|---|---|"]
    L += [f"| {e['date']} | {e['contract_id']} | {e['counterparty']} | {e['what']} | {e['action']} |" for e in res["calendar"]]
    L += ["", "## Register", "", "| Contract | Counterparty | Ends | Auto-renew | Notice (days) | Payment (days) | Unsupported fields |", "|---|---|---|---|---|---|---|"]
    L += [f"| {r['contract_id']} | {r['counterparty']} | {r['end_date']} | {'yes' if r['auto_renew'] else 'no'} | {r['notice_days'] or '-'} | {r['payment_terms_days'] or '-'} | {', '.join(r['unsupported_fields']) or '-'} |" for r in res["register"]]
    L += ["", "## Checks", ""] + ([f"- **{i['severity']}** {i['contract_id']}: {i['message']}" for i in res["issues"]] or ["- none"])
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("extractions", type=Path)
    p.add_argument("--as-of", required=True)
    p.add_argument("--horizon-days", type=int, default=120)
    p.add_argument("--contracts-dir", type=Path)
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    try:
        data = json.loads(a.extractions.read_text(encoding="utf-8"))
        res = build(data if isinstance(data, list) else [data], date.fromisoformat(a.as_of), a.horizon_days, a.contracts_dir)
    except (ValueError, FileNotFoundError, KeyError, TypeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res))
    return 0 if not any(i["severity"] == "high" for i in res["issues"]) else 1


if __name__ == "__main__":
    sys.exit(main())
