#!/usr/bin/env python3
"""Audit readiness: SOC 2 evidence gaps and live access problems in one fix list.

An auditor tests two things for logical access: that the controls ran (the
evidence) and that the result holds (who has access today). Security often
checks the first and finds the second during fieldwork. This workflow runs
both skills on the same company's data and adds the check auditors make
between them: is every leaver in HR also in the offboarding log the
deprovisioning test is run on?

1. Leavers are taken from the HR roster, the full population, and compared
   with IT's offboarding log. A leaver missing from the log is a population gap.
2. soc2-evidence-check runs on the evidence index, with the HR leavers.
3. access-review runs on today's entitlements.
4. Findings are mapped to controls and merged into one list, ordered by
   severity, with an owner and a fix-by date before fieldwork starts.

Usage:
  run_audit_readiness.py [--data DIR] --start 2026-07-01 --end 2026-12-31 \
      --as-of 2027-01-15 --fieldwork 2027-02-01 [--format json|md]
"""
import argparse
import csv
import json
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parent.parent / "skills"
ACCESS_CONTROL = {"TERMINATED_ACTIVE": "CC6.2", "ORPHAN_ACCOUNT": "CC6.2", "SOD_CONFLICT": "CC6.3",
                  "SELF_APPROVED": "CC6.2", "PRIVILEGED_NO_APPROVAL": "CC6.2", "DORMANT": "CC6.2",
                  "LEAVE_PRIVILEGED": "CC6.3", "SERVICE_ACCOUNT": "CC6.1"}
OWNER = {"CC6.1": "security", "CC6.2": "IT access management", "CC6.3": "control owner and finance",
         "deprovisioning": "IT access management", "population": "HR and IT"}
SEV = {"high": 0, "medium": 1, "low": 2}


def run_skill(skill, script, args):
    p = subprocess.run([sys.executable, str(SKILLS / skill / "scripts" / script), *args, "--format", "json"],
                       capture_output=True, text=True)
    if p.returncode not in (0, 1) or not p.stdout.strip():
        raise RuntimeError(f"{skill}/{script} failed: {p.stderr.strip()[:300]}")
    return json.loads(p.stdout)


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [{k.strip().lower(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def readiness(data, start, end, as_of, fieldwork):
    hr = read(data / "hr.csv")
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    leavers = [h for h in hr if h["status"].lower() == "terminated" and h.get("termination_date")
               and s <= date.fromisoformat(h["termination_date"]) <= e]
    logged = {r["employee"].lower() for r in read(data / "offboarding_log.csv")}
    items = []
    for h in leavers:
        if h["user_id"].lower() not in logged:
            items.append({"severity": "high", "control": "population", "source": "HR vs offboarding log",
                          "issue": f"{h['name']} left on {h['termination_date']} but is not in the offboarding log, "
                                   "so the deprovisioning test would not cover them",
                          "fix": "add every HR leaver to the log and re-run the deprovisioning check on the full list"})

    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp) / "terminations_from_hr.csv"
        with open(t, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["employee", "termination_date"])
            w.writerows((h["user_id"], h["termination_date"]) for h in leavers)
        soc2 = run_skill("soc2-evidence-check", "evidence_check.py", [
            str(data / "evidence.csv"), "--start", start, "--end", end, "--as-of", as_of,
            "--controls", str(data / "controls.json"), "--terminations", str(t), "--removals", str(data / "removals.csv")])
    access = run_skill("access-review", "access_review.py", [
        str(data / "entitlements.csv"), "--hr", str(data / "hr.csv"), "--as-of", as_of, "--policy", str(data / "access_policy.json")])

    holds = {}
    for f in access["findings"]:
        if f["code"] == "TERMINATED_ACTIVE":
            holds[(f["user_id"].lower(), (f["role"] or "").split(":")[0].lower())] = f
    access_fix = {
        "TERMINATED_ACTIVE": "remove the access now and keep the ticket as evidence",
        "ORPHAN_ACCOUNT": "disable the account until an owner claims it",
        "SOD_CONFLICT": "remove one role, document a compensating control, or approve a time-limited exception",
        "SELF_APPROVED": "have the right approver confirm the access now, or remove it",
        "PRIVILEGED_NO_APPROVAL": "have the right approver confirm the access now, or remove it",
        "DORMANT": "remove the access",
        "LEAVE_PRIVILEGED": "suspend the privileged role until the person returns",
        "SERVICE_ACCOUNT": "name an owner, the reason for the access and a key rotation date",
    }
    merged = set()
    for f in soc2["findings"]:
        if f["control"] == "deprovisioning":
            system = f["issue"].split(" ")[0].lower()
            user = f["detail"].split(" ")[0].lower()
            if (user, system) in holds:
                merged.add((user, system))
                continue
            fix = ("confirm in the system: if the access is still there, remove it now; record the removal date in the log"
                   if "never removed" in f["issue"] else "record a late-removal exception with the reason, and check activity in between")
        else:
            fix = "fill the gap honestly or record an exception; never backdate"
        items.append({"severity": f["severity"], "control": f["control"], "source": "evidence check",
                      "issue": f["issue"] + (f" ({f['period']})" if f.get("period") else "") + f": {f['detail']}", "fix": fix})
    for f in access["findings"]:
        key = (f["user_id"].lower(), (f["role"] or "").split(":")[0].lower())
        note = "; the removal log also has no removal for it" if f["code"] == "TERMINATED_ACTIVE" and key in merged else ""
        items.append({"severity": f["severity"], "control": ACCESS_CONTROL.get(f["code"], "CC6.2"), "source": "access review",
                      "issue": f"{f['code']} {f['user_id']} {f['role']}: {f['detail']}{note}",
                      "fix": access_fix.get(f["code"], "review the access")})
    days_left = (date.fromisoformat(fieldwork) - date.fromisoformat(as_of)).days
    for it in items:
        it["owner"] = OWNER.get(it["control"], "control owner")
        lead = {"high": 0.25, "medium": 0.5, "low": 0.9}[it["severity"]]
        it["fix_by"] = (date.fromisoformat(as_of) + timedelta(days=max(1, int(days_left * lead)))).isoformat()
    items.sort(key=lambda x: (SEV[x["severity"]], x["control"], x["issue"]))
    by_control = {}
    for it in items:
        c = by_control.setdefault(it["control"], {"high": 0, "medium": 0, "low": 0})
        c[it["severity"]] += 1
    return {
        "window": {"start": start, "end": end}, "as_of": as_of, "fieldwork": fieldwork, "days_to_fieldwork": days_left,
        "evidence_readiness_pct": soc2["summary"]["readiness_pct"],
        "summary": {s_: sum(i["severity"] == s_ for i in items) for s_ in ("high", "medium", "low")},
        "leavers_in_window": len(leavers),
        "leavers_missing_from_offboarding_log": sum(1 for i in items if i["control"] == "population"),
        "by_control": by_control, "fix_list": items,
    }


def to_md(res):
    s = res["summary"]
    L = [f"# Audit readiness: {res['days_to_fieldwork']} days to fieldwork ({res['fieldwork']})", "",
         f"Evidence: {res['evidence_readiness_pct']}% of control periods clean. Fix list: {s['high']} high, {s['medium']} medium, "
         f"{s['low']} low. {res['leavers_missing_from_offboarding_log']} of {res['leavers_in_window']} leavers missing from the offboarding log.", "",
         "| Severity | Control | Issue | Fix | Owner | Fix by |", "|---|---|---|---|---|---|"]
    L += [f"| {i['severity']} | {i['control']} | {i['issue']} | {i['fix']} | {i['owner']} | {i['fix_by']} |" for i in res["fix_list"]]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(HERE / "data"))
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--as-of", required=True)
    ap.add_argument("--fieldwork", required=True)
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    try:
        res = readiness(Path(a.data), a.start, a.end, a.as_of, a.fieldwork)
    except (RuntimeError, OSError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_md(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
