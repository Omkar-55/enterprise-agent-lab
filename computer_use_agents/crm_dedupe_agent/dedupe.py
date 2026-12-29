"""Duplicate detection and merge planning for CRM accounts, in plain code.

Rules a sales-ops team can read and argue with:
- Two accounts are the same company if their GSTINs match, or if neither GSTIN contradicts the other and both
  the website domain and the normalised name match.
- Two different GSTINs are never merged, however alike the names are. That pair is reported instead.
- The older record survives (it carries the history). For each field the survivor's value is kept, unless it is
  empty, or the field is a phone number and the other record was updated more recently.
- Every merge waits for a person's approval, because a CRM merge can't be undone. Pairs whose records have different
  owners with open deals are marked so the approver can settle the handover first.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field

MERGE_FIELDS = ["name", "gstin", "domain", "phone", "city", "owner"]
_SUFFIX = re.compile(r"\b(private|pvt|limited|ltd|llp|inc|co|company)\b\.?", re.I)


def norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _SUFFIX.sub("", name.lower()))


@dataclass
class Merge:
    id: str
    master: str
    other: str
    choices: dict[str, str]          # field -> "master" or "other"
    result: dict[str, str]           # field -> value the merged record should show
    reason: str
    owner_conflict: str = ""
    outcome: str = "pending"         # pending, submitted, declined, done, not done

    def describe(self) -> str:
        return f"merge {self.other} into {self.master}"


@dataclass
class Review:
    a: str
    b: str
    detail: str


@dataclass
class Plan:
    merges: list[Merge] = field(default_factory=list)
    review: list[Review] = field(default_factory=list)


def same_company(a: dict, b: dict) -> tuple[bool, str]:
    ga, gb = a.get("gstin", ""), b.get("gstin", "")
    if ga and gb and ga != gb:
        return False, "different GSTINs"
    if ga and ga == gb:
        return True, f"same GSTIN {ga}"
    if a.get("domain") and a["domain"] == b.get("domain") and norm_name(a["name"]) == norm_name(b["name"]):
        return True, f"same domain {a['domain']} and name"
    return False, ""


def make_plan(accounts: list[dict]) -> Plan:
    plan = Plan()
    accts = sorted(accounts, key=lambda a: (a["created"], a["id"]))
    merged_away: set[str] = set()
    n = 0
    for a, b in itertools.combinations(accts, 2):
        if a["id"] in merged_away or b["id"] in merged_away:
            continue
        same, why = same_company(a, b)
        if not same:
            if why == "different GSTINs" and norm_name(a["name"]) == norm_name(b["name"]):
                plan.review.append(Review(a["id"], b["id"], f"Same name \"{a['name']}\" / \"{b['name']}\" but different GSTINs "
                                          f"({a['gstin']}, {b['gstin']}): different companies, not merged"))
            continue
        master, other = a, b  # a is older
        choices, result = {}, {}
        for f in MERGE_FIELDS:
            mv, ov = master.get(f, ""), other.get(f, "")
            pick = "master"
            if not mv and ov:
                pick = "other"
            elif f == "phone" and mv and ov and mv != ov and other["updated"] > master["updated"]:
                pick = "other"
            choices[f] = pick
            result[f] = ov if pick == "other" else mv
        conflict = ""
        if master["owner"] != other["owner"] and int(master.get("open_opps") or 0) and int(other.get("open_opps") or 0):
            conflict = f"{master['owner']} and {other['owner']} both have open deals; the merged account goes to {master['owner']}"
        n += 1
        plan.merges.append(Merge(f"M{n}", master["id"], other["id"], choices, result, why, conflict))
        merged_away.add(other["id"])
    return plan
