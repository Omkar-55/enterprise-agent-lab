"""Fraud alerts, a transparent risk scorecard, and the review rules.

A points-based scorecard rather than a black-box model, so every score can
be explained to the analyst, the customer and an auditor: each rule that
fires adds points and a reason. The bank, customers and transactions are
invented for the demo.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Txn:
    time: str
    kind: str  # "card", "upi_out", "upi_in", "login"
    amount: int
    counterparty: str
    note: str = ""


@dataclass
class Alert:
    id: str
    customer: str
    account_age_days: int
    avg_txn: int  # customer's usual transaction size, last 90 days
    home_city: str
    channel: str
    txns: list[Txn]
    flags: dict = field(default_factory=dict)  # facts the scorecard reads


ALERTS = [
    Alert("FA-7101", "R. Iyer", 2900, 2_400, "Chennai", "card", [
        Txn("01:12", "login", 0, "New device, Lagos IP"),
        Txn("01:14", "card", 48_999, "Electronics, online"),
        Txn("01:16", "card", 47_500, "Electronics, online"),
    ], {"new_device": True, "foreign_ip": True, "night": True, "velocity": 2, "amount_x": 20}),
    Alert("FA-7102", "S. Khan", 1400, 18_000, "Pune", "card", [
        Txn("13:40", "card", 21_500, "Airline, online", "Booked a flight to Goa"),
    ], {"amount_x": 1.2}),
    Alert("FA-7103", "Vertex Traders (current account)", 41, 9_000, "Surat", "upi", [
        Txn("10:02", "upi_in", 9_800, "14 different senders", "14 credits under ₹10,000 in 2 hours"),
        Txn("12:15", "upi_out", 1_32_000, "New beneficiary, Kolkata", "Sent on within minutes"),
    ], {"new_account": True, "many_small_in": 14, "pass_through": True, "new_beneficiary": True}),
    Alert("FA-7104", "M. Das", 3650, 4_000, "Kolkata", "upi", [
        Txn("19:05", "upi_out", 25_000, "New beneficiary", "Customer called: paying a contractor"),
    ], {"new_beneficiary": True, "amount_x": 6, "customer_confirmed": True}),
    Alert("FA-7105", "A. Mehta", 900, 3_500, "Delhi", "card", [
        Txn("09:30", "card", 1, "Unknown merchant, card test"),
        Txn("09:31", "card", 1, "Unknown merchant, card test"),
        Txn("09:33", "card", 19_999, "Gift cards, online"),
    ], {"card_testing": True, "amount_x": 5.7, "velocity": 3}),
]

# (flag, test on its value, points, reason). Kept in one place so risk teams can tune and audit it.
RULES = [
    ("foreign_ip", lambda v: v, 20, "Login from a foreign IP"),
    ("new_device", lambda v: v, 15, "New device just before the payment"),
    ("night", lambda v: v, 5, "Between midnight and 5 AM"),
    ("velocity", lambda v: v >= 2, 15, "Several payments within minutes"),
    ("amount_x", lambda v: v >= 5, 15, "Much larger than this customer's usual payments"),
    ("card_testing", lambda v: v, 70, "₹1 test charges right before a payment (card testing)"),
    ("new_account", lambda v: v, 10, "Account opened less than 90 days ago"),
    ("many_small_in", lambda v: v >= 10, 40, "Many small credits from different senders"),
    ("pass_through", lambda v: v, 25, "Money sent on within minutes of arriving"),
    ("new_beneficiary", lambda v: v, 10, "First payment to this beneficiary"),
    ("customer_confirmed", lambda v: v, -35, "Customer confirmed the payment on a recorded call"),
]

# Facts that only mean something together: (test on all flags, points, reason).
COMBOS = [
    (lambda f: f.get("new_device") and f.get("foreign_ip"), 20, "New device and foreign IP together (likely takeover)"),
    (lambda f: f.get("night") and f.get("amount_x", 0) >= 5, 20, "A large payment in the middle of the night"),
]
KNOWN_FLAGS = {r[0] for r in RULES}
STRONG = {"card_testing", "pass_through"}  # never released on the scorecard alone

BANDS = [(70, "High"), (40, "Medium"), (0, "Low")]
ACTIONS = {"release": "Release", "hold": "Hold and contact the customer", "block": "Block card or account",
           "sar": "Escalate for a suspicious activity report"}
RECOMMEND = {"High": "block", "Medium": "hold", "Low": "release"}
BLOCK_REASONS = ["Account takeover", "Card testing", "Mule account", "Customer reported fraud"]


def score(a: Alert) -> tuple[int, list[tuple[str, int]]]:
    fired = []
    for flag, test, points, reason in RULES:
        if flag in a.flags and test(a.flags[flag]):
            fired.append((reason, points))
    for test, points, reason in COMBOS:
        if test(a.flags):
            fired.append((reason, points))
    return max(0, min(100, sum(p for _, p in fired))), fired


def band(s: int) -> str:
    return next(name for limit, name in BANDS if s >= limit)


def mule_pattern(a: Alert) -> bool:
    return bool(a.flags.get("many_small_in", 0) >= 10 and a.flags.get("pass_through"))


def recommend(a: Alert) -> str:
    """Mule patterns go to a report whatever the score; otherwise the band decides."""
    return "sar" if mule_pattern(a) else RECOMMEND[band(score(a)[0])]


def needs_second_look(a: Alert) -> str:
    """Why the scorecard isn't sure about this one, or ''. Such cases go to a second analyst, whatever the band.

    Fail safe: a case close to a band line, a case with a strong signal the scorecard still wants to release,
    or a case with facts the scorecard doesn't know is never decided on the scorecard alone.
    """
    s, _ = score(a)
    why = []
    if any(abs(s - limit) < 10 for limit, _ in BANDS if limit):
        why.append(f"score {s} is close to a band line")
    if recommend(a) == "release" and (STRONG & {k for k, v in a.flags.items() if v} or a.flags.get("many_small_in", 0) >= 10
                                      or (a.flags.get("new_device") and a.flags.get("foreign_ip"))):
        if not a.flags.get("customer_confirmed"):
            why.append("a strong fraud signal with a release recommendation")
    unknown = set(a.flags) - KNOWN_FLAGS
    if unknown:
        why.append("facts the scorecard doesn't know: " + ", ".join(sorted(unknown)))
    return "; ".join(why)


def decide_rules(a: Alert, action: str, reason: str, note: str, reviewer: str) -> list[str]:
    """Problems that stop a decision. Four-eyes: releasing a High case needs a second reviewer."""
    s, _ = score(a)
    b = band(s)
    problems = []
    if action not in ACTIONS:
        problems.append("Pick an action.")
    if action == "block" and reason not in BLOCK_REASONS:
        problems.append("Pick a reason for the block.")
    if action == "release" and b == "High" and not reviewer.strip():
        problems.append("Releasing a High-risk case needs a second reviewer's name (four-eyes rule).")
    elif action == "release" and needs_second_look(a) and not reviewer.strip():
        problems.append(f"The scorecard isn't sure about this case ({needs_second_look(a)}), so releasing it needs "
                        "a second reviewer's name.")
    rec = recommend(a)
    if action in ACTIONS and action != rec and len(note.strip()) < 15:
        problems.append(f"The scorecard recommends '{ACTIONS[rec]}'. Write a note of at least 15 characters "
                        "to do something else.")
    if action == "sar" and not mule_pattern(a):
        problems.append("A suspicious activity report needs a pattern like pass-through of many small credits; "
                        "this case doesn't show one.")
    return problems


def inr(x: float) -> str:
    s = str(int(round(x)))
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "₹" + ",".join(groups + [tail])


def facts(a: Alert) -> str:
    """The case facts a narrative may use, as text, for the grounding check."""
    lines = [f"{a.customer}, account {a.account_age_days} days old, usual payment {inr(a.avg_txn)}, home {a.home_city}."]
    lines += [f"{t.time} {t.kind} {inr(t.amount)} {t.counterparty} {t.note}" for t in a.txns]
    return "\n".join(lines)
