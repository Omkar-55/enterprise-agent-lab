"""Manufacturing quality deviation: non-conformance report, containment, disposition and corrective action.

All data is made up. Code decides everything that has a rule: how serious the
defect is (from the characteristic's class on the control plan), which
batches to quarantine (every batch from the same line and part since the last
passing check), which dispositions are allowed, and when the report can close.
The model only reads the operator's report.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

NOW = datetime(2026, 12, 29, 14, 30)

PARTS = {  # part: (name, customer)
    "BRK-220": ("Brake caliper bracket", "Auto OEM North"),
    "HSG-118": ("Pump housing", "Industrial Pumps Co"),
    "CVR-305": ("Battery cover", "EV Packs Ltd"),
}
CONTROL_PLAN = {  # (part, characteristic): (spec, class) - class: safety, key, standard
    ("BRK-220", "bolt torque"): ("45 to 50 Nm", "safety"),
    ("BRK-220", "bore diameter"): ("12.00 to 12.05 mm", "key"),
    ("HSG-118", "leak test"): ("No bubbles at 6 bar for 30 s", "key"),
    ("HSG-118", "surface finish"): ("Ra 1.6 or better", "standard"),
    ("CVR-305", "paint adhesion"): ("Cross-hatch 4B or better", "standard"),
    ("CVR-305", "clip fit"): ("Push force 20 to 35 N", "key"),
}
SEVERITY = {"safety": "Critical", "key": "Major", "standard": "Minor"}
# Each line's production log: (batch, part, line, start, end, qty)
BATCHES = [
    ("B-2286", "BRK-220", "Line 3", "2026-12-29 06:00", "2026-12-29 08:00", 400),
    ("B-2288", "BRK-220", "Line 3", "2026-12-29 08:00", "2026-12-29 10:00", 400),
    ("B-2290", "BRK-220", "Line 3", "2026-12-29 10:00", "2026-12-29 12:00", 400),
    ("B-2291", "BRK-220", "Line 3", "2026-12-29 12:00", "2026-12-29 14:30", 500),
    ("B-2287", "HSG-118", "Line 1", "2026-12-29 06:00", "2026-12-29 10:00", 300),
    ("B-2289", "HSG-118", "Line 1", "2026-12-29 10:00", "2026-12-29 14:30", 340),
    ("B-2292", "CVR-305", "Line 2", "2026-12-29 08:00", "2026-12-29 14:30", 900),
]
SHIPPED = {"B-2286": "Auto OEM North, truck left 09:15", "B-2287": "Industrial Pumps Co, truck left 11:00"}
LAST_GOOD_CHECK = {  # (part, characteristic): last passing in-process check
    ("BRK-220", "bolt torque"): "2026-12-29 07:30",
    ("BRK-220", "bore diameter"): "2026-12-29 13:00",
    ("HSG-118", "leak test"): "2026-12-29 11:45",
    ("HSG-118", "surface finish"): "2026-12-29 07:00",
    ("CVR-305", "paint adhesion"): "2026-12-29 12:00",
    ("CVR-305", "clip fit"): "2026-12-29 13:30",
}
HISTORY = {  # past root causes for this characteristic, most common first: (cause, times, typical fix)
    "bolt torque": [("Torque tool out of calibration", 3, "Recalibrate and add a daily torque check on a test joint"),
                    ("Wrong tool program after changeover", 2, "Lock tool programs per part number in the line controller")],
    "leak test": [("O-ring missing or pinched", 4, "Add an O-ring presence sensor before the press")],
    "clip fit": [("Mould wear on the clip cavity", 2, "Re-cut the cavity and add a weekly gauge check")],
    "paint adhesion": [("Surface not cleaned before painting", 2, "Add a wash-time interlock")],
    "bore diameter": [("Tool wear on the boring bar", 3, "Shorten tool life in the counter by 20%")],
    "surface finish": [("Worn polishing pads", 1, "Change pads every shift")],
}
DISPOSITIONS = {
    "rework": "Rework and re-inspect 100%",
    "sort": "Sort 100%, scrap the failures",
    "scrap": "Scrap the batch",
    "use_as_is": "Use as is (needs the customer's written concession)",
}


def dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


@dataclass
class Action:
    id: str
    kind: str  # containment | correction | corrective | effectiveness
    text: str
    owner: str
    due: datetime
    done: bool = False


@dataclass
class NCR:
    id: str
    part: str
    characteristic: str
    line: str
    found: datetime
    defects: int | None
    sample: int | None
    description: str
    batches: list[str] = field(default_factory=list)
    disposition: dict = field(default_factory=dict)  # batch -> disposition
    root_cause: str = ""
    whys: list[str] = field(default_factory=list)
    actions: list[Action] = field(default_factory=list)
    customer_notified: bool = False
    closed: bool = False

    @property
    def cls(self) -> str:
        return CONTROL_PLAN[(self.part, self.characteristic)][1]

    @property
    def severity(self) -> str:
        return SEVERITY[self.cls]


def suspect_batches(part: str, characteristic: str, line: str, found: datetime) -> list[str]:
    """Every batch of this part on this line made after the last passing check, up to now."""
    since = dt(LAST_GOOD_CHECK[(part, characteristic)])
    return [b for b, p, ln, start, end, _ in BATCHES if p == part and ln == line and dt(end) > since
            and dt(start) <= found]


def allowed_dispositions(n: NCR) -> dict[str, str]:
    out = dict(DISPOSITIONS)
    if n.cls == "safety":
        out.pop("use_as_is")  # never on a safety characteristic
    return out


def default_actions(n: NCR) -> list[Action]:
    due = lambda h: n.found + timedelta(hours=h)  # noqa: E731
    in_plant = [b for b in n.batches if b not in SHIPPED]
    acts = [Action("A1", "containment", f"Quarantine {', '.join(in_plant) or 'the line output'} and tag the racks red",
                   "Shift supervisor", due(1)),
            Action("A2", "containment", f"Check the {n.characteristic} on the next 50 units before restarting {n.line}",
                   "Quality inspector", due(2))]
    shipped = [b for b in n.batches if b in SHIPPED]
    if shipped:
        acts.append(Action("A3", "containment", f"Tell {PARTS[n.part][1]} about {', '.join(shipped)} "
                                                "(already shipped) and arrange a sort at their site",
                           "Customer quality engineer", due(4)))
    return acts


def plan_corrective(n: NCR) -> None:
    fix = next((f for c, _, f in HISTORY.get(n.characteristic, []) if c == n.root_cause), "")
    days = {"Critical": 7, "Major": 14, "Minor": 30}[n.severity]
    existing = {a.kind for a in n.actions}
    if "corrective" not in existing:
        n.actions.append(Action(f"A{len(n.actions) + 1}", "corrective", fix or f"Fix the cause: {n.root_cause}",
                                "Process engineer", n.found + timedelta(days=days)))
    if "effectiveness" not in existing:
        n.actions.append(Action(f"A{len(n.actions) + 1}", "effectiveness",
                                f"Confirm zero {n.characteristic} failures over the next 10 production days",
                                "Quality engineer", n.found + timedelta(days=days + 10)))


def can_close(n: NCR) -> list[str]:
    p = []
    undecided = [b for b in n.batches if b not in n.disposition]
    if undecided:
        p.append(f"Disposition missing for {', '.join(undecided)}.")
    if any(a.kind == "containment" and not a.done for a in n.actions):
        p.append("Containment actions are still open.")
    if not n.root_cause:
        p.append("No root cause chosen.")
    if not any(a.kind == "corrective" for a in n.actions):
        p.append("No corrective action planned.")
    if any(b in SHIPPED for b in n.batches) and not n.customer_notified:
        p.append("Shipped batches are affected and the customer hasn't been told.")
    return p
