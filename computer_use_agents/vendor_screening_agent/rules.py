"""Turn what the three registries show into one decision per vendor: clear, hold, review or reject, with the reasons.

The decision is made here, in code the procurement and compliance leads can read, never by the browsing model. The
model only finds pages; the harness reads the fields from those pages itself.
"""

from __future__ import annotations

import csv
import re
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

NAME_MATCH = 0.85      # a listed name this close to the vendor's is a possible match
PERSON_MATCH = 0.90    # stricter for people, whose names repeat more often
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
STALE_RETURNS = 3      # months without a GST return before we ask why (as of December 2026)


@dataclass
class Decision:
    vendor_id: str
    name: str
    decision: str  # clear | hold | review | reject
    reasons: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def load_vendors(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def norm(name: str) -> str:
    s = re.sub(r"[^a-z0-9 ]", " ", name.lower().replace("&", " and "))
    words = {"pvt": "private", "ltd": "limited", "co": "company", "corp": "corporation"}
    return " ".join(words.get(w, w) for w in s.split())


def core(name: str) -> str:
    """The name without its legal form, for comparing against lists that spell the form differently."""
    drop = {"private", "limited", "llp", "company", "fze", "llc", "inc", "plc", "corporation"}
    return " ".join(w for w in norm(name).split() if w not in drop)


def similar(a: str, b: str) -> float:
    return SequenceMatcher(None, core(a), core(b)).ratio()


def _months_since(month: str, now=(2026, 12)) -> int | None:
    m = re.match(r"([A-Za-z]+) (\d{4})", month or "")
    if not m or m.group(1) not in MONTHS:
        return None
    return (now[0] - int(m.group(2))) * 12 + now[1] - (MONTHS.index(m.group(1)) + 1)


def decide(v: dict, company: dict | None, gst: dict | None, hits: dict[str, list[dict]]) -> Decision:
    """company: name, reg_no, status, directors. gst: legal, status, last_return. hits: searched name -> listed entries."""
    d = Decision(v["vendor_id"], v["name"], "clear")
    rank = {"clear": 0, "hold": 1, "review": 2, "reject": 3}

    def worse(level: str, why: str) -> None:
        d.reasons.append(why)
        if rank[level] > rank[d.decision]:
            d.decision = level

    if company is None:
        worse("review", "no company with this registration number in the company registry")
    else:
        if company.get("reg_no") != v["reg_no"]:
            worse("review", f"the registry shows registration {company.get('reg_no')}, not {v['reg_no']}")
        if company.get("status") != "Active":
            worse("reject", f"the company registry shows it as {company.get('status', 'unknown').lower()}")
        if norm(company.get("name", "")) != norm(v["name"]):
            worse("review", f"registered name is {company.get('name')!r}, not {v['name']!r}")
    if gst is None:
        worse("review", "the GSTIN is not found on the GST portal")
    else:
        if gst.get("status") != "Active":
            worse("hold", f"GSTIN is {gst.get('status', 'unknown').lower()}: invoices won't carry input tax credit; ask the vendor")
        if norm(gst.get("legal", "")) != norm(v["name"]):
            worse("review", f"GST legal name is {gst.get('legal')!r}")
        gap = _months_since(gst.get("last_return", ""))
        if gap is not None and gap > STALE_RETURNS and gst.get("status") == "Active":
            worse("review", f"no GST return filed since {gst['last_return']}")
    for searched, entries in hits.items():
        person = searched != v["name"]
        for e in entries:
            score = similar(searched, e["name"])
            same_country = e.get("country", "").lower() == v["country"].lower()
            if score >= (PERSON_MATCH if person else NAME_MATCH):
                who = f"director {searched}" if person else "the vendor"
                if same_country and not person:
                    worse("reject", f"{who} matches {e['name']} on the {e['list']} ({e['id']}), same country")
                else:
                    worse("review", f"{who} may be {e['name']} on the {e['list']} ({e['id']}, {e['country']}): "
                                    "a person confirms or clears the match")
            else:
                d.notes.append(f"{searched}: listed name {e['name']} ({e['country']}) is not a close match ({score:.0%}); dismissed")
    return d


def as_dict(d: Decision) -> dict:
    return asdict(d)
