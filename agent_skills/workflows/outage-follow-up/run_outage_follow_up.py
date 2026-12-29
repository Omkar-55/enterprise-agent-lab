#!/usr/bin/env python3
"""Outage follow-up: from the incident to SLA credits and customer calls.

After an outage, engineering writes the postmortem, support closes tickets,
finance works out SLA credits and account owners worry about renewals. Each
team sees one part. This workflow chains three skills over the same outage:

1. incident-postmortem: impact start, recovery and impact minutes from the
   metric against the SLO.
2. support-ticket-triage: whether the first-response SLA was met on the
   tickets raised about the outage.
3. customer-health-score: health and renewal timing per account.

It then adds the month's earlier downtime per service, works out each affected
account's monthly availability against its contracted commitment, prices any
SLA credit from the credit schedule, and gives each account one next step:
  credit_and_call   owed a credit and renewing soon or unhealthy: the account owner calls this week
  credit            owed a credit: finance issues it before the customer asks
  call              not owed a credit, but renewing soon or unhealthy, or its outage ticket missed SLA
  note              affected, nothing owed: send the postmortem summary
  not_affected      does not use the service that went down

Usage:
  run_outage_follow_up.py [--data DIR] --as-of 2026-12-29 [--format json|md]
"""
import argparse
import calendar
import csv
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parent.parent / "skills"


def run_skill(skill, script, args, ok=(0, 1)):
    p = subprocess.run([sys.executable, str(SKILLS / skill / "scripts" / script), *args, "--format", "json"],
                       capture_output=True, text=True)
    if p.returncode not in ok or not p.stdout.strip():
        raise RuntimeError(f"{skill}/{script} failed: {(p.stderr or p.stdout).strip()[:300]}")
    return json.loads(p.stdout)


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [{k.strip().lower(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def credit_pct(availability, commitment, tiers):
    shortfall = commitment - availability
    pct = 0
    for t in sorted(tiers, key=lambda t: t["below_commitment_by_pct_points"]):
        if shortfall > t["below_commitment_by_pct_points"]:
            pct = t["credit_pct"]
    return pct


def follow_up(data, as_of):
    inc = run_skill("incident-postmortem", "timeline.py", ["timeline", str(data / "events.csv"), "--metric", str(data / "error_rate.csv")],
                    ok=(0,))
    m = inc["metrics"]
    service, impact = inc["service"], float(m["impact_duration_min"])
    sched = json.loads((data / "sla_credits.json").read_text())
    year, month = map(int, sched["month"].split("-"))
    month_min = calendar.monthrange(year, month)[1] * 24 * 60
    downtime = {service: impact}
    for r in read(data / "prior_downtime.csv"):
        if r["date"].startswith(sched["month"]):
            downtime[r["service"]] = downtime.get(r["service"], 0.0) + float(r["minutes"])

    first_ticket_time = min(r["created_at"] for r in read(data / "tickets.csv"))
    now = max(r.get("first_response_at") or r["created_at"] for r in read(data / "tickets.csv"))
    triage = run_skill("support-ticket-triage", "sla_queue.py", [str(data / "tickets.csv"), "--now", now], ok=(0,))
    ticket_account = {r["ticket_id"]: r["account_id"] for r in read(data / "tickets.csv")}
    tickets = {}
    for t in triage["queue"]:
        tickets.setdefault(ticket_account[t["ticket_id"]], []).append(
            {"ticket_id": t["ticket_id"], "priority": t["priority"], "first_response": t["status"]})

    health = run_skill("customer-health-score", "health.py", [str(data / "accounts.csv"), "--as-of", as_of], ok=(0,))
    hmap = {a["account_id"]: a for a in health["accounts"]}
    at_risk = set(health["renewal_risk"])

    out = []
    for acc in read(data / "accounts.csv"):
        aid = acc["account_id"]
        services = [s.strip() for s in acc.get("services", "").split(";") if s.strip()]
        h = hmap[aid]
        row = {"account_id": aid, "name": acc["name"], "arr": float(acc["arr"]), "tier": h["tier"],
               "days_to_renewal": h["days_to_renewal"], "renewal_at_risk": aid in at_risk,
               "affected": service in services, "tickets": tickets.get(aid, [])}
        if not row["affected"]:
            row.update(action="not_affected", credit=0.0, availability_pct=None)
            out.append(row)
            continue
        worst = max(downtime.get(s, 0.0) for s in services if s in downtime) if services else 0.0
        mins = downtime[service] if service in services else worst
        avail = round(100 * (1 - mins / month_min), 3)
        commit = float(acc["uptime_commitment_pct"])
        pct = credit_pct(avail, commit, sched["tiers"])
        credit = round(float(acc["monthly_fee"]) * pct / 100, 2)
        missed = any(t["first_response"] in ("missed", "breached") for t in row["tickets"])
        risky = row["renewal_at_risk"] or h["tier"] != "green"
        if credit and risky:
            action = "credit_and_call"
        elif credit:
            action = "credit"
        elif risky or missed:
            action = "call"
        else:
            action = "note"
        row.update(downtime_min=mins, availability_pct=avail, commitment_pct=commit, credit_pct=pct, credit=credit,
                   ticket_sla_missed=missed, action=action)
        out.append(row)
    order = ["credit_and_call", "credit", "call", "note", "not_affected"]
    out.sort(key=lambda r: (order.index(r["action"]), -r["arr"]))
    return {
        "incident": {"service": service, "impact_start": m["impact_start"], "recovered": m["recovered"],
                     "impact_min": impact, "month_downtime_min": downtime[service],
                     "error_budget_burned_pct": m["error_budget_burned_pct"], "first_ticket": first_ticket_time},
        "credits_owed": round(sum(r["credit"] for r in out), 2),
        "arr_affected": sum(r["arr"] for r in out if r["affected"]),
        "arr_affected_and_at_risk": sum(r["arr"] for r in out if r["affected"] and r["renewal_at_risk"]),
        "accounts": out,
    }


def to_md(res):
    i = res["incident"]
    L = [f"# Outage follow-up: {i['service']}, {i['impact_start']} to {i['recovered']}", "",
         f"{i['impact_min']:.0f} minutes of impact ({i['month_downtime_min']:.0f} minutes this month in all). "
         f"SLA credits owed: {res['credits_owed']:,.0f}. Affected ARR {res['arr_affected']:,.0f}, of which "
         f"{res['arr_affected_and_at_risk']:,.0f} renews soon and is at risk.", "",
         "| Account | ARR | Health | Availability vs commitment | Credit | Outage tickets | Next step |", "|---|---|---|---|---|---|---|"]
    for r in res["accounts"]:
        av = f"{r['availability_pct']}% vs {r['commitment_pct']}%" if r.get("availability_pct") is not None else "-"
        tk = ", ".join(f"{t['ticket_id']} {t['first_response']}" for t in r["tickets"]) or "-"
        L.append(f"| {r['name']} | {r['arr']:,.0f} | {r['tier']}, renews in {r['days_to_renewal']}d | {av} | "
                 f"{r['credit']:,.0f} | {tk} | {r['action']} |")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(HERE / "data"))
    ap.add_argument("--as-of", required=True)
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    try:
        res = follow_up(Path(a.data), a.as_of)
    except (RuntimeError, OSError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_md(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
