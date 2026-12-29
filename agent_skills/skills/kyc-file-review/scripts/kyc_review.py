#!/usr/bin/env python3
"""KYC file review: is each customer's file complete, current and consistent?

Per customer, against the segment's requirements: missing document categories,
documents that are expired or expiring soon, unverified documents, name and
date-of-birth mismatches between documents, periodic KYC update due or
overdue by risk rating, and for companies, beneficial owners above the
threshold without their own KYC. Result per file: complete, action_needed or
blocked (an overdue update, an expired document or a missing category).

Standard library only. The file holds document types and attributes, never
full ID numbers.

Usage:
  kyc_review.py customer_files.json --as-of 2026-12-29 [--requirements requirements.json] [--format json|md]
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _messy as messy  # noqa: E402  shared readers, see agent_skills/shared/_messy.py

DEFAULT_REQ = Path(__file__).resolve().parent.parent / "assets" / "requirements.json"
STOP = {"PVT", "PRIVATE", "LTD", "LIMITED", "LLP"}


def key(name):
    return " ".join(w for w in re.sub(r"[^A-Z ]", " ", (name or "").upper()).split() if w not in STOP)


def add_years(d, n):
    try:
        return d.replace(year=d.year + n)
    except ValueError:  # 29 Feb
        return d.replace(year=d.year + n, day=28)


def review_file(c, req, as_of):
    seg = req["segments"].get(c["segment"])
    if seg is None:
        raise ValueError(f"{c['customer_id']}: unknown segment {c['segment']!r}")
    F = []

    def f(sev, code, detail):
        F.append({"severity": sev, "code": code, "detail": detail})

    docs = c.get("documents", [])
    types = {d["type"] for d in docs}
    for cat, accepted in seg["required"].items():
        have = [t for t in accepted if t in types]
        if not have:
            f("blocking", "MISSING_DOCUMENT", f"no {cat.replace('_', ' ')} document (any of: {', '.join(accepted)})")
        elif cat == "business_proof" and len(have) < seg.get("business_proof_min", 1):
            f("blocking", "MISSING_DOCUMENT", f"{len(have)} business proof document(s); policy needs {seg['business_proof_min']}")
    for d in docs:
        if d.get("expiry_date"):
            exp = date.fromisoformat(d["expiry_date"])
            if exp < as_of:
                f("blocking", "EXPIRED_DOCUMENT", f"{d['type']} expired on {exp.isoformat()}")
            elif exp <= as_of + timedelta(days=req["expiry_warning_days"]):
                f("action", "EXPIRING_DOCUMENT", f"{d['type']} expires on {exp.isoformat()}")
        if d.get("verified") is False:
            f("action", "UNVERIFIED_DOCUMENT", f"{d['type']} has not been verified against the original or the issuer")
    # consistency across person documents (for companies, entity name across entity documents)
    expected = c.get("proprietor") if c["segment"] == "sole_proprietor" else c["name"]
    person_docs = [d for d in docs if d.get("name") and d["type"] not in ("gst_certificate", "udyam_certificate", "shop_establishment_licence")]
    for d in person_docs:
        score = difflib.SequenceMatcher(None, key(d["name"]), key(expected)).ratio()
        if score < 1.0:
            sev = "action" if score >= req["name_match_threshold"] else "blocking"
            f(sev, "NAME_MISMATCH", f"{d['type']} shows '{d['name']}' vs '{expected}' (similarity {score:.2f})")
    dobs = {d["dob"] for d in docs if d.get("dob")}
    if len(dobs) > 1:
        f("blocking", "DOB_MISMATCH", f"dates of birth differ across documents: {', '.join(sorted(dobs))}")
    # periodic update
    last = date.fromisoformat(c["last_kyc_date"]) if c.get("last_kyc_date") else None
    yrs = req["periodic_update_years"][c.get("risk", "high")]
    if last is None:
        f("blocking", "NO_KYC_DATE", "no last KYC date on record")
        due = None
    else:
        due = add_years(last, yrs)
        if due < as_of:
            f("blocking", "PERIODIC_UPDATE_OVERDUE", f"{c.get('risk')} risk: update was due {due.isoformat()} ({yrs}-year cycle)")
        elif due <= as_of + timedelta(days=90):
            f("action", "PERIODIC_UPDATE_DUE", f"update due {due.isoformat()}")
    # beneficial owners
    thr = seg.get("beneficial_owner_threshold_pct")
    if thr is not None:
        bos = c.get("beneficial_owners", [])
        if not bos:
            f("blocking", "NO_BENEFICIAL_OWNERS", "no beneficial owners listed")
        for bo in bos:
            if bo["stake_pct"] >= thr and not bo.get("kyc_on_file"):
                f("blocking", "BO_WITHOUT_KYC", f"{bo['name']} holds {bo['stake_pct']}% (threshold {thr}%) with no KYC on file")
        total = sum(b["stake_pct"] for b in bos)
        if bos and total < 100:
            f("action", "OWNERSHIP_INCOMPLETE", f"listed owners hold {total}%; confirm who holds the remaining {100 - total}%")
    status = "blocked" if any(x["severity"] == "blocking" for x in F) else ("action_needed" if F else "complete")
    return {"customer_id": c["customer_id"], "name": c["name"], "segment": c["segment"], "risk": c.get("risk"),
            "status": status, "next_periodic_update": due.isoformat() if due else None, "findings": F}


DOC_ALIASES = {"aadhaar card": "aadhaar", "aadhar": "aadhaar", "pan card": "pan", "photo": "photograph",
               "passport photo": "photograph", "dl": "driving_licence", "driving license": "driving_licence",
               "voter id card": "voter_id", "gst registration certificate": "gst_certificate", "gst": "gst_certificate",
               "udyam registration certificate": "udyam_certificate", "moa and aoa": "moa_aoa", "moa aoa": "moa_aoa"}


def normalise(c, req):
    """One customer file with the ways CRM exports write it read the same: segment Individual, risk High,
    document types Aadhaar Card or Photo, verified Yes or No, dates day first. A segment or risk the requirements
    don't know stops the run; a verified value that is neither yes nor no counts as not verified."""
    c = json.loads(json.dumps(c))
    cid = c.get("customer_id", "?")
    seg = messy.match(c.get("segment"), req["segments"])
    if seg is None:
        raise ValueError(f"{cid}: unknown segment {c.get('segment')!r}")
    c["segment"] = seg
    if c.get("risk") is not None:
        risk = messy.match(c["risk"], req["periodic_update_years"])
        if risk is None:
            raise ValueError(f"{cid}: unknown risk {c['risk']!r}; use one of {list(req['periodic_update_years'])}")
        c["risk"] = risk
    if c.get("last_kyc_date"):
        c["last_kyc_date"] = messy.parse_date(c["last_kyc_date"], f"{cid} last_kyc_date").isoformat()
    known = sorted({t for s in req["segments"].values() for ts in s["required"].values() for t in ts})
    for d in c.get("documents", []):
        t = messy.match(d.get("type"), known, DOC_ALIASES)
        d["type"] = t or messy.snake(d.get("type"))
        for k in ("dob", "expiry_date"):
            if d.get(k):
                d[k] = messy.parse_date(d[k], f"{cid} {d['type']} {k}").isoformat()
        if "verified" in d:
            d["verified"] = messy.yes_no(d["verified"], default=False)
    return c


def run(files, req, as_of):
    files = [normalise(c, req) for c in files]
    out = [review_file(c, req, as_of) for c in files]
    return {"as_of": as_of.isoformat(), "counts": {s: sum(r["status"] == s for r in out) for s in ("complete", "action_needed", "blocked")}, "files": out}


def to_markdown(res):
    c = res["counts"]
    L = [f"# KYC file review, {res['as_of']}", "", f"**Complete:** {c['complete']}  **Action needed:** {c['action_needed']}  **Blocked:** {c['blocked']}", "",
         "| Customer | Segment | Risk | Status | Findings |", "|---|---|---|---|---|"]
    for r in res["files"]:
        fs = "<br>".join(f"{x['severity']}: {x['detail']}" for x in r["findings"]) or "-"
        L.append(f"| {r['customer_id']} {r['name']} | {r['segment']} | {r['risk']} | {r['status']} | {fs} |")
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("files", type=Path)
    p.add_argument("--as-of", required=True)
    p.add_argument("--requirements", type=Path, default=DEFAULT_REQ)
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    try:
        res = run(messy.read_json(a.files), json.loads(a.requirements.read_text()), date.fromisoformat(a.as_of))
    except (FileNotFoundError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
