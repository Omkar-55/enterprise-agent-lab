#!/usr/bin/env python3
"""Vendor onboarding checks for Indian vendors, before the first PO.

Per vendor in the request file:
  - GSTIN format, state code and check digit; PAN inside the GSTIN matches the PAN given
  - PAN format; entity type (4th character) matches the declared constitution;
    5th character matches the first letter of the legal name (for non-individuals)
  - GST state matches the address state
  - IFSC format (4 letters, 0, 6 characters) and account number length
  - Udyam (MSME) number format; if MSME, payment terms over 45 days are flagged
  - duplicates against the existing vendor master: same PAN, GSTIN or bank
    account, or a very similar name
  - screening of legal name and directors against an internal watchlist

Each vendor gets: ready, needs_review or reject, with the findings.
Standard library only. Format checks are offline; they do not prove that a
number is registered (that needs the GST portal or a verification API).

Usage:
  check_vendors.py requests.csv --master vendor_master.csv [--watchlist watchlist.csv]
                   [--reference reference_data.json] [--format json|md]
"""
from __future__ import annotations

import argparse
import csv
import difflib
import json
import re
import sys
from pathlib import Path


_NUM_WITH_COMMAS = re.compile(r"-?\d{1,3}(,\d{2,3})+(\.\d+)?")
_PLAIN_NUM = re.compile(r"\d+(\.\d+)?")
_CURRENCY_MARK = re.compile(r"^(?:rs\.?|inr|usd|\u20b9|\$|\u20ac|\u00a3)\s*", re.I)


class CleanDictReader(csv.DictReader):
    """csv.DictReader for real exports: headers like ' Invoice Date ' become
    'invoice_date', cells are trimmed, grouped numbers like 1,20,000.50 lose
    their commas, (1,200) becomes -1200, a leading currency mark (Rs., INR, a
    rupee or dollar sign) is dropped from amounts, and blank rows and header
    rows repeated mid-file (two exports pasted together) are skipped."""

    @property
    def fieldnames(self):
        names = csv.DictReader.fieldnames.fget(self)
        if not names:
            return names
        return [re.sub(r"[\s\-]+", "_", (h or "").strip().lower()) for h in names]

    @fieldnames.setter
    def fieldnames(self, value):
        csv.DictReader.fieldnames.fset(self, value)

    def __next__(self):
        while True:
            row = super().__next__()
            cells = [v.strip() if isinstance(v, str) else "" for v in row.values()]
            if not any(cells):
                continue
            if [re.sub(r"[\s\-]+", "_", c.lower()) for c in cells[:len(self.fieldnames)]] == self.fieldnames:
                continue
            break
        out = {}
        for k, v in row.items():
            if isinstance(v, str):
                v = v.strip()
                neg = v.startswith("(") and v.endswith(")")
                core = v[1:-1].strip() if neg else v
                bare = _CURRENCY_MARK.sub("", core, count=1).strip()
                if bare != core and (_NUM_WITH_COMMAS.fullmatch(bare) or _PLAIN_NUM.fullmatch(bare)):
                    core = bare
                    v = core if not neg else v
                if _NUM_WITH_COMMAS.fullmatch(core) or (neg and _PLAIN_NUM.fullmatch(core)):
                    v = ("-" if neg else "") + core.replace(",", "")
            out[k] = v
        return out

DEFAULT_REF = Path(__file__).resolve().parent.parent / "assets" / "reference_data.json"
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
UDYAM_RE = re.compile(r"^UDYAM-[A-Z]{2}-[0-9]{2}-[0-9]{7}$")
STOP = {"PVT", "PRIVATE", "LTD", "LIMITED", "LLP", "INDIA", "THE", "AND", "CO", "COMPANY", "INC"}


def gstin_check_digit(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        prod = CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += prod // 36 + prod % 36
    return CHARS[(36 - total % 36) % 36]


def name_key(name: str) -> str:
    words = re.sub(r"[^A-Z0-9 ]", " ", name.upper()).split()
    return " ".join(w for w in words if w not in STOP)


def similar(a: str, b: str) -> float:
    """Name similarity that does not depend on word order: 'Lokande, Arvind' and 'Arvind Lokande' match."""
    ka, kb = name_key(a), name_key(b)
    in_order = difflib.SequenceMatcher(None, ka, kb).ratio()
    sorted_words = difflib.SequenceMatcher(None, " ".join(sorted(ka.split())), " ".join(sorted(kb.split()))).ratio()
    return max(in_order, sorted_words)


def ident(v: str) -> str:
    """PAN, GSTIN and IFSC as typed: drop spaces, hyphens and dots, and use capitals."""
    return re.sub(r"[^A-Z0-9]", "", (v or "").upper())


def read(path, required=(), what=None):
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = CleanDictReader(f)
        rows = [{k: (v or "").strip() for k, v in row.items() if k} for row in r]
        cols = r.fieldnames or []
    missing = [c for c in required if c not in cols]
    if missing:
        raise ValueError(f"{Path(path).name}: missing columns {missing}")
    rows = [x for x in rows if any(x.values())]
    if what and not rows:
        raise ValueError(f"{Path(path).name}: no {what} rows")
    return rows


def check_vendor(v, master, watchlist, ref):
    F = []

    def find(sev, code, msg):
        F.append({"severity": sev, "code": code, "detail": msg})

    pan = ident(v.get("pan", ""))
    gstin = ident(v.get("gstin", ""))
    name = v.get("legal_name", "")
    constitution = v.get("constitution", "").lower()

    # PAN
    if not pan:
        find("high", "PAN_MISSING", "PAN is required for TDS and vendor creation.")
    elif not PAN_RE.match(pan):
        find("high", "PAN_FORMAT", f"PAN {pan} is not 5 letters, 4 digits, 1 letter.")
    else:
        etype = ref["pan_entity_types"].get(pan[3])
        if etype is None:
            find("high", "PAN_ENTITY_CODE", f"4th character '{pan[3]}' is not a valid PAN holder type.")
        elif constitution and etype != constitution:
            find("medium", "PAN_ENTITY_MISMATCH", f"PAN says {etype} but the form says {constitution}.")
        key = name_key(name)
        if etype and etype != "individual" and key and pan[4] != key[0]:
            find("medium", "PAN_NAME_LETTER", f"5th character '{pan[4]}' does not match the first letter of '{name}'.")

    # GSTIN
    if gstin:
        if not GSTIN_RE.match(gstin):
            find("high", "GSTIN_FORMAT", f"GSTIN {gstin} does not have the 15-character structure.")
        else:
            if gstin_check_digit(gstin[:14]) != gstin[14]:
                find("high", "GSTIN_CHECKSUM", f"GSTIN {gstin} fails the check digit (expected {gstin_check_digit(gstin[:14])}); likely a typo.")
            state = ref["gst_state_codes"].get(gstin[:2])
            if state is None:
                find("high", "GSTIN_STATE_CODE", f"State code {gstin[:2]} is not valid.")
            elif v.get("state") and state.lower() != v["state"].lower():
                find("medium", "GSTIN_STATE_MISMATCH", f"GSTIN is registered in {state}, address is in {v['state']}; ask for the GSTIN of that state.")
            if pan and gstin[2:12] != pan:
                find("high", "GSTIN_PAN_MISMATCH", f"PAN inside GSTIN is {gstin[2:12]}, PAN given is {pan}.")
    elif v.get("gst_registered", "yes").lower() in ("yes", "y", "true"):
        find("high", "GSTIN_MISSING", "Vendor says it is GST registered but gave no GSTIN.")

    # Bank
    ifsc = ident(v.get("ifsc", ""))
    acct = re.sub(r"[\s\-.]", "", v.get("bank_account", ""))
    if not IFSC_RE.match(ifsc):
        find("high", "IFSC_FORMAT", f"IFSC {ifsc or '(blank)'} is not 4 letters + 0 + 6 characters.")
    if not re.fullmatch(r"[0-9]{9,18}", acct):
        find("high", "ACCOUNT_FORMAT", "Bank account number should be 9 to 18 digits.")
    if v.get("bank_account_name") and similar(v["bank_account_name"], name) < 0.8:
        find("high", "ACCOUNT_NAME_MISMATCH", f"Account holder '{v['bank_account_name']}' does not match legal name '{name}'; third-party accounts are a fraud risk.")

    # MSME
    udyam = v.get("udyam", "").upper()
    if udyam:
        if not UDYAM_RE.match(udyam):
            find("medium", "UDYAM_FORMAT", f"Udyam number {udyam} is not in the form UDYAM-XX-00-0000000.")
        terms = v.get("payment_terms_days")
        if terms and int(terms) > ref["msme_payment_days_max"]:
            find("medium", "MSME_PAYMENT_TERMS", f"MSME vendor with {terms}-day terms; the MSMED Act caps agreed payment terms to MSME suppliers at {ref['msme_payment_days_max']} days.")

    # Duplicates
    for m in master:
        same = []
        if pan and ident(m.get("pan", "")) == pan:
            same.append("PAN")
        if gstin and ident(m.get("gstin", "")) == gstin:
            same.append("GSTIN")
        if acct and re.sub(r"[\s\-.]", "", m.get("bank_account", "")) == acct:
            same.append("bank account")
        if same:
            sev = "high" if "bank account" in same and "PAN" not in same else "medium"
            find(sev, "DUPLICATE_VENDOR", f"Same {', '.join(same)} as existing vendor {m['vendor_id']} ({m['legal_name']}).")
        elif similar(m["legal_name"], name) >= ref["fuzzy_name_threshold"]:
            find("medium", "SIMILAR_NAME", f"Name is close to existing vendor {m['vendor_id']} ({m['legal_name']}); check it is not a duplicate.")

    # Watchlist
    people = [name] + [d.strip() for d in v.get("directors", "").split(";") if d.strip()]
    for w in watchlist:
        for p in people:
            if similar(w["name"], p) >= ref["fuzzy_name_threshold"]:
                find("high", "WATCHLIST_HIT", f"'{p}' is close to watchlist entry '{w['name']}' ({w.get('reason', 'no reason given')}); compliance must clear it.")

    sevs = {f["severity"] for f in F}
    blocking = {"GSTIN_PAN_MISMATCH", "PAN_FORMAT", "PAN_MISSING", "ACCOUNT_NAME_MISMATCH"}
    status = "reject" if any(f["code"] in blocking for f in F) else ("needs_review" if sevs else "ready")
    return {"request_id": v.get("request_id"), "legal_name": name, "status": status, "findings": F}


def run(requests, master, watchlist, ref):
    out = [check_vendor(v, master, watchlist, ref) for v in requests]
    counts = {s: sum(r["status"] == s for r in out) for s in ("ready", "needs_review", "reject")}
    return {"counts": counts, "vendors": out}


def to_markdown(res):
    c = res["counts"]
    L = ["# Vendor onboarding checks", "", f"**Ready:** {c['ready']}  **Needs review:** {c['needs_review']}  **Reject:** {c['reject']}", "",
         "| Request | Vendor | Status | Findings |", "|---|---|---|---|"]
    for v in res["vendors"]:
        fs = "<br>".join(f"{f['severity']}: {f['code']}: {f['detail']}" for f in v["findings"]) or "-"
        L.append(f"| {v['request_id']} | {v['legal_name']} | {v['status']} | {fs} |")
    L += ["", "_Format and consistency checks only. Confirm GSTIN status on the GST portal and the bank account by penny drop before the first payment._", ""]
    return "\n".join(L)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("requests", type=Path)
    p.add_argument("--master", type=Path, required=True)
    p.add_argument("--watchlist", type=Path)
    p.add_argument("--reference", type=Path, default=DEFAULT_REF)
    p.add_argument("--format", choices=["json", "md"], default="json")
    a = p.parse_args(argv)
    try:
        res = run(read(a.requests, ("legal_name", "pan"), "vendor request"),
                  read(a.master, ("vendor_id", "legal_name")),
                  read(a.watchlist, ("name",)) if a.watchlist else [], json.loads(a.reference.read_text()))
    except (FileNotFoundError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
