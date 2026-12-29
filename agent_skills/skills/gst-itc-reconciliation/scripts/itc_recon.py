#!/usr/bin/env python3
"""GST input tax credit (ITC) reconciliation: purchase register against GSTR-2B.

Matches each purchase invoice in the books to the supplier-filed GSTR-2B by
supplier GSTIN and invoice number (INV/0042 and inv-42 are the same number),
then sorts every invoice into one status with the ITC that can be claimed now
and the ITC at risk:

  MATCHED            tax agrees within tolerance: claim
  VALUE_MISMATCH     tax differs: claim the lower amount, ask for an amendment
  TAX_HEAD_MISMATCH  IGST in one, CGST plus SGST in the other
  ITC_NOT_AVAILABLE  2B marks the invoice as not eligible
  MISSING_IN_2B      supplier has not filed it: chase, and the date the claim window closes
  CLAIM_WINDOW_PASSED  not in 2B and past the claim deadline in the policy file
  PROBABLE_MATCH     same supplier, tax and date but another number: check, not claimed
  NOT_IN_BOOKS       in 2B, not booked: find the invoice or report it
  INVALID_GSTIN      the books' GSTIN fails the format or check digit

A probable match is never counted as claimable: the script says it is not sure
rather than guess. Standard library only.

Usage:
  itc_recon.py purchase_register.csv gstr2b.csv --as-of 2026-12-29 [--policy recon_policy.json] [--format json|md]
Exit code 1 when any ITC needs action or review, 2 on bad input.
"""
import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path


_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d-%b-%Y", "%d %b %Y", "%Y/%m/%d", "%d-%B-%Y", "%d %B %Y")


def parse_date(s, what="date"):
    """Dates as exports write them: ISO (with or without a time), or day first
    (DD/MM/YYYY, DD-Mon-YYYY). Month-first dates are not guessed."""
    s = (s or "").strip()
    if not s:
        raise ValueError(f"{what} is blank")
    if len(s) > 10 and s[4:5] == "-" and s[10:11] in ("T", " "):
        s = s[:10]
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"{what} {s!r} is not a date this script reads; use YYYY-MM-DD or DD/MM/YYYY")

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

DEFAULT_POLICY = Path(__file__).resolve().parent.parent / "assets" / "match_policy.json"




class InputError(Exception):
    pass


CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
TAX = ("igst", "cgst", "sgst")
CHASE = ("MISSING_IN_2B", "VALUE_MISMATCH", "TAX_HEAD_MISMATCH")
REVIEW = ("PROBABLE_MATCH", "ITC_NOT_AVAILABLE", "INVALID_GSTIN")
REQUIRED = ["supplier_gstin", "invoice_no", "invoice_date", "taxable_value", "igst", "cgst", "sgst"]


def gstin_ok(g):
    if not GSTIN_RE.match(g):
        return False
    total = 0
    for i, ch in enumerate(g[:14]):
        prod = CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += prod // 36 + prod % 36
    return CHARS[(36 - total % 36) % 36] == g[14]


def inv_key(s):
    """INV/2026/0042, inv-2026-42 and INV 2026 042 are the same invoice number."""
    s = re.sub(r"\d+", lambda m: str(int(m.group())), (s or "").upper())
    return "".join(ch for ch in s if ch.isalnum())


def num(v, what):
    try:
        return float(str(v or "0").replace(",", "").strip() or 0)
    except ValueError:
        raise InputError(f"{what}: not a number: {v!r}") from None


def read(path, source):
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = CleanDictReader(f)
        missing = [c for c in REQUIRED if c not in (r.fieldnames or [])]
        if missing:
            raise InputError(f"{Path(path).name}: missing column(s) {', '.join(missing)}")
        rows = []
        for row in r:
            where = f"{Path(path).name} line {r.line_num}"
            g = row["supplier_gstin"].strip().upper()
            rows.append({"source": source, "line": r.line_num, "gstin": g, "supplier": row.get("supplier_name", "").strip(),
                         "invoice_no": row["invoice_no"].strip(), "key": (g, inv_key(row["invoice_no"])),
                         "date": parse_date(row["invoice_date"], f"{where} invoice_date"),
                         "taxable": num(row["taxable_value"], where),
                         **{t: num(row[t], f"{where} {t}") for t in TAX},
                         "itc_available": (row.get("itc_available") or "Y").strip().upper() not in ("N", "NO", "FALSE", "0")})
    if not rows:
        raise InputError(f"{Path(path).name}: no invoice rows")
    return rows


def tax_total(r):
    return round(sum(r[t] for t in TAX), 2)


def fy_deadline(d, policy):
    """Last date to claim ITC for an invoice: the policy's day after the end of its financial year (April to March)."""
    fy_end_year = d.year + 1 if d.month >= 4 else d.year
    dl = policy["itc_claim_deadline"]
    return date(fy_end_year, dl["month"], dl["day"])


def reconcile(books, portal, as_of, policy):
    tol = policy["tolerance_inr"]
    by_key = defaultdict(list)
    for p in portal:
        by_key[p["key"]].append(p)
    used = set()
    rows, notes = [], []

    def out(status, b, p, itc_now, at_risk, action, detail=""):
        ref = b or p
        rows.append({"status": status, "supplier_gstin": ref["gstin"], "supplier": (b or {}).get("supplier") or (p or {}).get("supplier", ""),
                     "invoice_no": ref["invoice_no"], "invoice_date": ref["date"].isoformat(),
                     "tax_in_books": tax_total(b) if b else 0.0, "tax_in_2b": tax_total(p) if p else 0.0,
                     "itc_claimable_now": round(itc_now, 2), "itc_at_risk": round(at_risk, 2), "action": action, "detail": detail})

    dup = defaultdict(int)
    for b in books:
        dup[b["key"]] += 1
    for b in books:
        if dup[b["key"]] > 1:
            notes.append(f"invoice {b['invoice_no']} from {b['gstin']} is booked {dup[b['key']]} times; only one can be claimed")
        if not gstin_ok(b["gstin"]):
            twin = next((p for p in portal if id(p) not in used and p["key"][1] == b["key"][1]
                         and abs(tax_total(p) - tax_total(b)) <= tol), None)
            if twin:
                used.add(id(twin))
            out("INVALID_GSTIN", b, twin, 0, tax_total(b), "Correct the supplier GSTIN in the books; ITC cannot be matched until it is right",
                "fails the GSTIN format or check digit" + (f"; 2B has this invoice under {twin['gstin']}, so the books likely have a typo" if twin else ""))
            continue
        cands = [p for p in by_key.get(b["key"], []) if id(p) not in used]
        if cands:
            p = cands[0]
            used.add(id(p))
            tb, tp = tax_total(b), tax_total(p)
            heads_b = "igst" if b["igst"] else "cgst+sgst"
            heads_p = "igst" if p["igst"] else "cgst+sgst"
            if not p["itc_available"]:
                out("ITC_NOT_AVAILABLE", b, p, 0, tb, "The 2B marks this invoice as ITC not available; check why before claiming",
                    "itc_available is N in GSTR-2B")
            elif heads_b != heads_p and abs(tb - tp) <= tol:
                out("TAX_HEAD_MISMATCH", b, p, 0, tb, "Supplier charged a different tax head; ask for a corrected invoice or amendment",
                    f"books {heads_b}, 2B {heads_p}")
            elif abs(tb - tp) <= tol:
                out("MATCHED", b, p, tb, 0, "Claim")
            else:
                out("VALUE_MISMATCH", b, p, min(tb, tp), abs(tb - tp), "Claim the lower amount; ask the supplier to amend or issue a note",
                    f"books {tb:,.2f} vs 2B {tp:,.2f}")
            continue
        # not found by number: look for the same supplier and the same tax, which may be a typo in the number
        near = [p for p in portal if id(p) not in used and p["gstin"] == b["gstin"]
                and abs(tax_total(p) - tax_total(b)) <= tol and abs((p["date"] - b["date"]).days) <= policy["probable_match_days"]]
        if near:
            p = near[0]
            out("PROBABLE_MATCH", b, p, 0, tax_total(b), "Check the invoice number; same supplier, tax and date but a different number",
                f"2B has {p['invoice_no']}")
            used.add(id(p))
            continue
        dl = fy_deadline(b["date"], policy)
        days_left = (dl - as_of).days
        when = f"claim window closes {dl.isoformat()}" + (" (passed)" if days_left < 0 else f" ({days_left} days)")
        if days_left < 0:
            out("CLAIM_WINDOW_PASSED", b, None, 0, tax_total(b), "Not in 2B and the claim window has passed; ask your tax adviser before writing it off", when)
        else:
            out("MISSING_IN_2B", b, None, 0, tax_total(b), "Chase the supplier to file; do not claim until it shows in 2B", when)
    for p in portal:
        if id(p) in used:
            continue
        out("NOT_IN_BOOKS", None, p, 0, 0, "Find the invoice; book it if it is genuine, or report it to the supplier if not",
            "in GSTR-2B but not in the purchase register")
    order = ["INVALID_GSTIN", "CLAIM_WINDOW_PASSED", "MISSING_IN_2B", "VALUE_MISMATCH", "TAX_HEAD_MISMATCH", "ITC_NOT_AVAILABLE", "PROBABLE_MATCH", "NOT_IN_BOOKS", "MATCHED"]
    rows.sort(key=lambda r: (order.index(r["status"]), -r["itc_at_risk"], r["invoice_no"]))
    chase = defaultdict(lambda: {"invoices": 0, "itc_at_risk": 0.0})
    for r in rows:
        if r["status"] in CHASE:
            c = chase[(r["supplier_gstin"], r["supplier"])]
            c["invoices"] += 1
            c["itc_at_risk"] = round(c["itc_at_risk"] + r["itc_at_risk"], 2)
    counts = defaultdict(int)
    for r in rows:
        counts[r["status"]] += 1
    windows = [r for r in rows if r["status"] == "MISSING_IN_2B" and "closes" in r["detail"]]
    summary = {
        "itc_in_books": round(sum(tax_total(b) for b in books), 2),
        "itc_in_2b": round(sum(tax_total(p) for p in portal), 2),
        "itc_claimable_now": round(sum(r["itc_claimable_now"] for r in rows), 2),
        "itc_at_risk_supplier_action": round(sum(r["itc_at_risk"] for r in rows if r["status"] in CHASE), 2),
        "itc_needs_review": round(sum(r["itc_at_risk"] for r in rows if r["status"] in REVIEW), 2),
        "itc_window_passed": round(sum(r["itc_at_risk"] for r in rows if r["status"] == "CLAIM_WINDOW_PASSED"), 2),
        "counts": dict(sorted(counts.items())),
    }
    return {"as_of": as_of.isoformat(), "summary": summary,
            "chase_suppliers": sorted(({"supplier_gstin": g, "supplier": n, **v} for (g, n), v in chase.items()), key=lambda x: -x["itc_at_risk"]),
            "rows": rows, "notes": sorted(set(notes))}


def to_md(res):
    s = res["summary"]
    L = [f"# GST input tax credit reconciliation, {res['as_of']}", "",
         f"**ITC in books:** {s['itc_in_books']:,.2f}  **In GSTR-2B:** {s['itc_in_2b']:,.2f}  "
         f"**Claimable now:** {s['itc_claimable_now']:,.2f}", "",
         f"**Needs the supplier:** {s['itc_at_risk_supplier_action']:,.2f}  **Needs your review, not claimed:** {s['itc_needs_review']:,.2f}  "
         f"**Claim window passed:** {s['itc_window_passed']:,.2f}", ""]
    if res["chase_suppliers"]:
        L += ["## Suppliers to chase", "", "| Supplier | GSTIN | Invoices | ITC at risk |", "|---|---|---|---|"]
        L += [f"| {c['supplier']} | {c['supplier_gstin']} | {c['invoices']} | {c['itc_at_risk']:,.2f} |" for c in res["chase_suppliers"]]
        L.append("")
    L += ["## Invoices", "", "| Status | Supplier | Invoice | Books | 2B | Claim now | At risk | Action |", "|---|---|---|---|---|---|---|---|"]
    for r in res["rows"]:
        L.append(f"| {r['status']} | {r['supplier']} | {r['invoice_no']} | {r['tax_in_books']:,.2f} | {r['tax_in_2b']:,.2f} | "
                 f"{r['itc_claimable_now']:,.2f} | {r['itc_at_risk']:,.2f} | {r['action']}{' (' + r['detail'] + ')' if r['detail'] else ''} |")
    for n in res["notes"]:
        L += ["", f"**Check:** {n}"]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("books")
    ap.add_argument("gstr2b")
    ap.add_argument("--as-of", required=True)
    ap.add_argument("--policy", default=str(Path(__file__).resolve().parent.parent / "assets" / "recon_policy.json"))
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    try:
        policy = json.loads(Path(a.policy).read_text())
        res = reconcile(read(a.books, "books"), read(a.gstr2b, "2b"), parse_date(a.as_of, "--as-of"), policy)
    except (InputError, OSError, ValueError, KeyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_md(res))
    s = res["summary"]
    return 1 if s["itc_at_risk_supplier_action"] or s["itc_needs_review"] or s["itc_window_passed"] else 0


if __name__ == "__main__":
    sys.exit(main())
