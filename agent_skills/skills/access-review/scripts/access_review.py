#!/usr/bin/env python3
"""User access review: who has access they should not, and the packet each
manager needs to certify their team's access.

Joins an entitlements export with the HR roster and an access policy. Finds:
  TERMINATED_ACTIVE   access still held by someone who has left (and logins after leaving)
  ORPHAN_ACCOUNT      account with no HR record and not a named service account
  SOD_CONFLICT        one person holds both roles of a conflicting pair
  SELF_APPROVED       access approved by the person who holds it
  PRIVILEGED_NO_APPROVAL  privileged role with no approver on record
  DORMANT             no login for longer than the policy allows
  LEAVE_PRIVILEGED    privileged access held while on leave
Then builds one review packet per manager with keep / revoke / decide per line.

Usage:
  access_review.py entitlements.csv --hr hr.csv --as-of 2026-12-29 [--policy p.json] [--format json|md]

entitlements.csv: user_id, system, role, granted_date, last_login, approved_by
hr.csv: user_id, name, status (active|leave|terminated), termination_date, department, manager_id
Exit code 1 when any high-severity finding exists.
"""
import argparse
import csv
import json
import re
import sys
from datetime import datetime, date
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SEV = {"high": 0, "medium": 1, "low": 2}


ID_COLUMNS = ("user_id", "approved_by", "manager_id")
LEAVER_WORDS = {"terminated", "left", "leaver", "exited", "resigned", "separated", "relieved", "inactive"}
NEVER_WORDS = {"never", "n/a", "na", "-", "--", "none", "null"}


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = csv.reader(f)
        header = [re.sub(r"[\s\-]+", "_", h.strip().lower()) for h in next(r, [])]
        rows = [dict(zip(header, [c.strip() for c in row])) for row in r if any(c.strip() for c in row)]
    for row in rows:
        for col in ID_COLUMNS:  # U2 in one system and u2 in HR are the same person
            if row.get(col):
                row[col] = row[col].lower()
    return rows


_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d-%b-%Y", "%d %b %Y")


def d(s):
    """ISO dates (or Never, N/A, a dash: no date) (with or without a time) or day first (20/12/2026, 20-Dec-2026). Month-first dates are not guessed."""
    s = (s or "").strip()
    if not s or s.lower() in NEVER_WORDS:
        return None
    if len(s) > 10 and s[4:5] == "-":
        s = s[:10]
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"date {s!r} is not one this script reads; use YYYY-MM-DD or DD/MM/YYYY")


def review(ents, hr, pol, as_of):
    people = {h["user_id"]: h for h in hr}
    roles_by_user = {}
    for e in ents:
        roles_by_user.setdefault(e["user_id"], set()).add(e["role"].lower())
    priv = {r.lower() for r in pol.get("privileged_roles", [])}
    svc = tuple(pol.get("service_account_prefixes", []))
    findings = []

    def add(sev, code, user, detail, role=None, action="revoke"):
        findings.append({"severity": sev, "code": code, "user_id": user, "role": role, "detail": detail,
                         "recommended": action})

    for e in ents:
        u, role = e["user_id"], e["role"].lower()
        h = people.get(u)
        last = d(e.get("last_login"))
        if h is None:
            if u.startswith(svc):
                add("low", "SERVICE_ACCOUNT", u, "service account: needs a named owner and a key rotation date",
                    role, "decide")
            else:
                add("high", "ORPHAN_ACCOUNT", u, "no HR record for this account", role)
            continue
        status = (h.get("status") or "").strip().lower()
        if status in LEAVER_WORDS:
            td = d(h.get("termination_date"))
            used = (f"; last login {last}, after leaving: treat as a possible security incident"
                    if last and td and last > td else "")
            add("high", "TERMINATED_ACTIVE", u, f"{h.get('name', u)} left on {td}{used}", role)
            continue
        if role in priv and not e.get("approved_by"):
            add("medium", "PRIVILEGED_NO_APPROVAL", u, "privileged role with no approver on record", role, "decide")
        if e.get("approved_by") and e["approved_by"] == u:
            add("high", "SELF_APPROVED", u, "access approved by the person who holds it", role, "decide")
        if last and (as_of - last).days > pol.get("dormant_days", 90):
            add("medium", "DORMANT", u, f"no login for {(as_of - last).days} days", role)
        elif not last:
            add("medium", "DORMANT", u, "never logged in", role)
        if status == "leave" and role in priv:
            add("low", "LEAVE_PRIVILEGED", u, f"{h.get('name', u)} is on leave with a privileged role", role, "decide")

    for rule in pol.get("sod_conflicts", []):
        a, b = (r.lower() for r in rule["roles"])
        for u, roles in roles_by_user.items():
            h = people.get(u)
            if a in roles and b in roles and h and (h.get("status") or "").strip().lower() not in LEAVER_WORDS:
                add(rule.get("severity", "high"), "SOD_CONFLICT", u, f"holds {a} and {b}: {rule['risk']}",
                    f"{a} + {b}", "decide")

    findings.sort(key=lambda f: (SEV[f["severity"]], f["code"], f["user_id"]))
    by_line = {}
    for f in findings:
        for role in (f["role"] or "").split(" + "):
            by_line.setdefault((f["user_id"], role), []).append(f)

    packets = {}
    for e in ents:
        u = e["user_id"]
        h = people.get(u)
        mgr = h.get("manager_id") if h else None
        reviewer = mgr or "security team"
        fs = by_line.get((u, e["role"].lower()), [])
        rec = "revoke" if any(f["recommended"] == "revoke" for f in fs) else ("decide" if fs else "keep")
        packets.setdefault(reviewer, []).append({
            "user_id": u, "name": h.get("name") if h else "", "role": e["role"], "recommended": rec,
            "why": "; ".join(f"{f['code']}: {f['detail']}" for f in fs)})
    names = {h["user_id"]: h.get("name", h["user_id"]) for h in hr}
    packet_list = [{"reviewer": r, "reviewer_name": names.get(r, r), "lines": sorted(v, key=lambda x: (x["recommended"] == "keep", x["user_id"])),
                    "to_revoke": sum(x["recommended"] == "revoke" for x in v),
                    "to_decide": sum(x["recommended"] == "decide" for x in v)} for r, v in sorted(packets.items())]
    return {
        "as_of": as_of.isoformat(),
        "summary": {"accounts": len(roles_by_user), "entitlements": len(ents),
                    "high": sum(f["severity"] == "high" for f in findings),
                    "medium": sum(f["severity"] == "medium" for f in findings),
                    "low": sum(f["severity"] == "low" for f in findings),
                    "recommended_revocations": sum(p["to_revoke"] for p in packet_list)},
        "findings": findings,
        "packets": packet_list,
    }


def to_md(res):
    s = res["summary"]
    L = [f"# Access review, {res['as_of']}", "",
         f"{s['entitlements']} entitlements on {s['accounts']} accounts. Findings: {s['high']} high, {s['medium']} medium, "
         f"{s['low']} low. {s['recommended_revocations']} revocations recommended.", "",
         "| Severity | Finding | User | Role | Detail |", "|---|---|---|---|---|"]
    L += [f"| {f['severity']} | {f['code']} | {f['user_id']} | {f['role']} | {f['detail']} |" for f in res["findings"]]
    L += ["", "## Review packets", ""]
    for p in res["packets"]:
        L.append(f"**{p['reviewer_name']}**: {len(p['lines'])} lines, {p['to_revoke']} to revoke, {p['to_decide']} to decide")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("entitlements")
    ap.add_argument("--hr", required=True)
    ap.add_argument("--as-of", required=True)
    ap.add_argument("--policy", default=str(HERE / "assets" / "access_policy.json"))
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    try:
        res = review(read(a.entitlements), read(a.hr), json.loads(Path(a.policy).read_text()), d(a.as_of))
    except (OSError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_md(res))
    return 1 if res["summary"]["high"] else 0


if __name__ == "__main__":
    sys.exit(main())
