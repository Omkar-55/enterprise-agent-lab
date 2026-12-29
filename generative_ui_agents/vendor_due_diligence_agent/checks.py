"""Third-party due diligence for a new vendor: ten checks whose evidence arrives one item at a time.

All companies, people, sources and findings are invented. The "sources" are canned so the demo
runs offline; a real build would call a company registry, the tax portal, a screening service,
a news search and the vendor's own security questionnaire. What matters here is the shape of the
run: checks run three at a time, evidence lands as it is found, a possible sanctions match stops
the verdict (not the run) until a person decides, and documents a reviewer adds change the result.

Risk rules (plain code, the same answer every run):
  * Inherent tier from the service: personal data or system access -> high; else medium or low
  * Each finding has a severity: info 0, low 5, medium 15, high 30
  * A confirmed sanctions match -> reject, whatever else
  * Any open "needs you" item -> no recommendation yet
  * A high finding with no condition that would fix it -> don't approve yet
  * High findings still open -> approve only with conditions, and only if the tier isn't high
    with two or more of them (then: don't approve yet)
"""

from __future__ import annotations

from dataclasses import dataclass, field

SEV = {"info": 0, "low": 5, "medium": 15, "high": 30}


@dataclass
class Evidence:
    check: str
    finding: str
    severity: str = "info"  # info | low | medium | high
    source: str = ""
    flag: str = ""  # "sanctions" for a possible match a person must decide
    condition: str = ""  # what has to happen before or after onboarding
    resolved_by: str = ""  # a document or decision that resolved it


@dataclass
class Vendor:
    key: str
    name: str
    service: str
    personal_data: bool
    system_access: bool
    annual_value: int
    checks: dict[str, list[Evidence]] = field(default_factory=dict)

    @property
    def tier(self) -> str:
        if self.personal_data or self.system_access:
            return "High"
        return "Medium" if self.annual_value >= 25_00_000 else "Low"


CHECKS = [
    ("registry", "Company registry"), ("tax", "Tax registration"), ("owners", "Beneficial ownership"),
    ("sanctions", "Sanctions and PEP screening"), ("media", "Adverse media"), ("finance", "Financial health"),
    ("security", "Information security"), ("privacy", "Data protection"), ("insurance", "Insurance"),
    ("references", "References"),
]
TITLE = dict(CHECKS)


def _e(check, finding, severity="info", source="", **kw):
    return Evidence(check, finding, severity, source, **kw)


def kestrel() -> Vendor:
    v = Vendor("kestrel", "Kestrel Analytics Private Limited", "Customer analytics on our loyalty data (processes personal data)",
               personal_data=True, system_access=False, annual_value=42_00_000)
    v.checks = {
        "registry": [_e("registry", "Active company, incorporated Mar 2017 in Bengaluru", source="Company registry extract"),
                     _e("registry", "Three directors on record; last annual return filed Oct 2026", source="Company registry extract")],
        "tax": [_e("tax", "Tax registration valid and active", source="Tax portal lookup"),
                _e("tax", "Returns filed on time for the last 12 months", source="Tax portal lookup")],
        "owners": [_e("owners", "Two founders hold 71%; a venture fund holds 24%", source="Shareholding filed with the registry"),
                   _e("owners", "No owner above 10% is a company in a high-risk jurisdiction", source="Shareholding filed with the registry")],
        "sanctions": [_e("sanctions", "Company name: no match on the screening lists", source="Screening lists (demo copy)"),
                      _e("sanctions", "Director Arjun Mehta: possible match with a listed person named Arjun Mehra (name score 0.86). "
                                      "Listed person born 1961; director's registry age suggests born 1988", "high",
                         "Screening lists (demo copy)", flag="sanctions")],
        "media": [_e("media", "No adverse news on the company in the last 5 years", source="News search (demo)"),
                  _e("media", "2025 article: brief outage of the vendor's dashboard, no data lost", "low", "News search (demo)")],
        "finance": [_e("finance", "Revenue grew from ₹18 crore to ₹26 crore over two years", source="Filed financial statements"),
                    _e("finance", "Loss-making but 20 months of cash at the current burn", "medium", "Filed financial statements",
                       condition="Ask for audited accounts each year")],
        "security": [_e("security", "Questionnaire: encryption at rest and in transit, single sign-on, MFA for staff",
                        source="Vendor security questionnaire"),
                     _e("security", "No SOC 2 or ISO 27001 report supplied", "high", "Vendor security questionnaire",
                        condition="Get a SOC 2 Type II or ISO 27001 report before go-live")],
        "privacy": [_e("privacy", "Data stored in India (Mumbai region)", source="Vendor security questionnaire"),
                    _e("privacy", "Data processing agreement not signed yet", "high", "Contract tracker",
                       condition="Sign the data processing agreement before any data is shared")],
        "insurance": [_e("insurance", "Cyber insurance cover of ₹2 crore; our standard for personal-data vendors is ₹5 crore",
                         "medium", "Certificate of insurance", condition="Raise cyber cover to ₹5 crore or accept the gap in writing")],
        "references": [_e("references", "Two retail customers gave positive references", source="Reference calls (notes)")],
    }
    return v


def northbay() -> Vendor:
    v = Vendor("northbay", "Northbay Metals LLP", "Steel brackets for store fixtures (no data, no system access)",
               personal_data=False, system_access=False, annual_value=68_00_000)
    v.checks = {
        "registry": [_e("registry", "Active partnership, registered Jun 2011 in Pune", source="Company registry extract")],
        "tax": [_e("tax", "Tax registration valid; two returns filed late in 2026", "low", "Tax portal lookup")],
        "owners": [_e("owners", "Two partners hold 50% each", source="Registry extract")],
        "sanctions": [_e("sanctions", "Firm and both partners: no match on the screening lists", source="Screening lists (demo copy)")],
        "media": [_e("media", "2024 news: fined by the state pollution board for effluent discharge; plant upgraded in 2025",
                     "medium", "News search (demo)", condition="Ask for the 2025 pollution board clearance")],
        "finance": [_e("finance", "Revenue flat at ₹40 crore; debt is 2.8 times yearly profit", "medium", "Filed financial statements"),
                    _e("finance", "Customer concentration: one buyer is 45% of sales", "low", "Filed financial statements")],
        "security": [_e("security", "No data or system access, so the security questionnaire isn't required", source="Policy")],
        "privacy": [_e("privacy", "No personal data shared, so no data processing agreement is needed", source="Policy")],
        "insurance": [_e("insurance", "Product liability cover ₹1 crore meets the standard for fixtures", source="Certificate of insurance")],
        "references": [_e("references", "One reference positive; one says deliveries slipped twice in 2026", "low", "Reference calls (notes)")],
    }
    return v


VENDORS = {"kestrel": kestrel, "northbay": northbay}


def schedule(v: Vendor, parallel: int = 3) -> list[Evidence]:
    """The order evidence arrives in: checks start in list order, `parallel` at a time, one item per tick each."""
    queue = [k for k, _ in CHECKS]
    running: list[tuple[str, list[Evidence]]] = []
    out: list[Evidence] = []
    while queue or running:
        while queue and len(running) < parallel:
            k = queue.pop(0)
            running.append((k, list(v.checks.get(k, []))))
        for item in list(running):
            k, items = item
            if items:
                out.append(items.pop(0))
            if not items:
                running.remove(item)
    return out


def assess(v: Vendor, found: list[Evidence], decisions: dict[str, str], complete: bool) -> dict:
    """Score and recommendation from what has been found so far."""
    open_ = [e for e in found if not e.resolved_by]
    score = sum(SEV[e.severity] for e in open_ if not (e.flag and decisions.get(e.flag) == "cleared"))
    pending = [e for e in found if e.flag and e.flag not in decisions]
    high_open = [e for e in open_ if e.severity == "high" and not e.flag]
    conditions = [e.condition for e in open_ if e.condition]
    if decisions.get("sanctions") == "confirmed":
        rec, why = "Reject", "A director was confirmed as a match on a sanctions list."
    elif pending:
        rec, why = "Waiting on you", "A possible sanctions match needs a person's decision before any recommendation."
    elif not complete:
        rec, why = "Running", "Checks are still running."
    elif any(not e.condition for e in high_open):
        rec, why = "Don't approve yet", "A high finding is open with nothing the vendor can do to fix it; a person has to look."
    elif v.tier == "High" and len(high_open) >= 2:
        rec, why = "Don't approve yet", f"{len(high_open)} high findings are open on a high-risk vendor; resolve them first."
    elif conditions:
        rec, why = "Approve with conditions", f"{len(conditions)} condition{'s' if len(conditions) != 1 else ''} to meet."
    else:
        rec, why = "Approve", "No open findings."
    band = "High" if score >= 60 else "Medium" if score >= 25 else "Low"
    return {"score": score, "band": band, "recommendation": rec, "why": why, "conditions": conditions,
            "pending": len(pending), "high_open": len(high_open)}
