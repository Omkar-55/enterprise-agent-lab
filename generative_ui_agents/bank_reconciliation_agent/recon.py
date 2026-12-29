"""Month-end bank reconciliation: bank statement lines matched to open ledger entries, in batches.

All data is made up. Matching is plain code, applied in this order to each bank line:
  1. Excluded by a rule the controller added (for example payroll, reconciled elsewhere)
  2. Exact: the narration carries the invoice number and the amount is equal
  3. Name: amount equal, date within 5 days, and the payee name matches the vendor (or a known alias)
  4. Split: one payment equal to two open invoices of the same vendor
  5. Within tolerance: as 2 or 3 but the bank paid less by up to the allowed bank charge
  6. Possible duplicate: same payee and amount as a line already matched today; never auto-matched
Anything else is an exception for a person. The controller can change the rules while the run is paused,
and earlier exceptions are checked again under the new rules before the run carries on.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

ACCOUNT = "Current account ending 4471"
PERIOD = "December 2026"

VENDORS = ["Acme Private Limited", "Bluefin Logistics", "Coral Packaging", "Deccan Steel", "Evergreen Facilities",
           "Fernhill Software", "Granite Office Supplies", "Harbor Freight Movers", "Indus Power", "Juniper Catering"]
BANK_NAMES = {v: v.upper().replace("PRIVATE LIMITED", "PVT LTD") for v in VENDORS}
BANK_NAMES["Acme Private Limited"] = "ACME PVT LTD"


@dataclass
class Ledger:
    id: str  # invoice number
    vendor: str
    amount: int
    due: date


@dataclass
class Bank:
    id: str
    day: date
    narration: str
    amount: int  # payments out are positive here; credits carry "CR" in the narration


@dataclass
class Rules:
    tolerance: int = 0
    aliases: dict = field(default_factory=dict)  # bank name -> vendor
    exclude: list = field(default_factory=list)  # narration keywords reconciled elsewhere

    def describe(self) -> list[str]:
        out = ["Exact: invoice number in the narration and the same amount",
               "Name: same amount within 5 days and the payee matches the vendor",
               "Split: one payment equal to two open invoices of the same vendor",
               f"Bank charges: up to ₹{self.tolerance} short is accepted as charges" if self.tolerance else
               "Bank charges: none accepted yet (any shortfall is an exception)",
               "Possible duplicates are never matched automatically"]
        out += [f"Alias (added by you): {b} is {v}" for b, v in self.aliases.items()]
        out += [f"Excluded (added by you): lines mentioning {k}" for k in self.exclude]
        return out


def data() -> tuple[list[Ledger], list[Bank]]:
    """47 bank lines and their ledger, built the same way every time."""
    ledger: list[Ledger] = []
    bank: list[Bank] = []
    d0 = date(2026, 12, 1)
    n = 0

    def inv(vendor: str, amount: int, day: int) -> Ledger:
        nonlocal n
        n += 1
        x = Ledger(f"INV-{5100 + n}", vendor, amount, d0 + timedelta(days=day))
        ledger.append(x)
        return x

    def line(day: int, narration: str, amount: int) -> None:
        bank.append(Bank(f"B{len(bank) + 1:02d}", d0 + timedelta(days=day), narration, amount))

    for i in range(30):  # clean payments with the invoice number in the narration
        v = VENDORS[i % len(VENDORS)]
        x = inv(v, 18_000 + (i * 7_919) % 140_000, i % 28)
        line(i % 28 + 1, f"NEFT/{BANK_NAMES[v]}/{x.id}", x.amount)
    for i, charge in enumerate([15, 25, 30, 45, 20]):  # bank charges deducted, no invoice number
        v = VENDORS[(i * 3 + 1) % len(VENDORS)]
        x = inv(v, 52_000 + i * 9_100, 5 + i * 4)
        line(6 + i * 4, f"RTGS/{BANK_NAMES[v]}", x.amount - charge)
    for i in range(4):  # payee shown as the bank's short name, no invoice number
        x = inv("Acme Private Limited", 41_500 + i * 3_250, 3 + i * 6)
        line(4 + i * 6, "IMPS/ACME PVT LTD/PAYMENT", x.amount)
    for i in range(2):  # one payment for two invoices
        v = VENDORS[5 + i]
        a, b = inv(v, 23_400 + i * 1_000, 10 + i * 5), inv(v, 16_600 + i * 500, 10 + i * 5)
        line(12 + i * 5, f"NEFT/{BANK_NAMES[v]}/BULK", a.amount + b.amount)
    for k in range(3):  # payroll, reconciled in the payroll system
        line(28, f"SALARY DEC 2026 BATCH {k + 1}", 4_25_000 + k * 37_500)
    dup = bank[7]
    line((dup.day - d0).days, dup.narration, dup.amount)  # the same payment sent twice
    line(14, "UPI/CR/9812233/REFUND", 3_499)
    line(22, "CHQ 004512 UNKNOWN PAYEE", 12_750)
    for i in range(2):  # invoices not paid yet (timing differences)
        inv(VENDORS[8 - i], 67_000 + i * 4_500, 27)
    order = sorted(range(len(bank)), key=lambda j: (bank[j].day, j))
    bank = [bank[j] for j in order]
    for i, b in enumerate(bank, 1):
        b.id = f"B{i:02d}"
    return ledger, bank


def _payee(narration: str) -> str:
    parts = narration.split("/")
    return parts[1] if len(parts) > 1 else ""


def _vendor_for(payee: str, rules: Rules) -> str | None:
    if payee in rules.aliases:
        return rules.aliases[payee]
    return next((v for v, b in BANK_NAMES.items() if b == payee and v != "Acme Private Limited"), None)


@dataclass
class Outcome:
    bank: str
    status: str  # matched | excluded | exception
    kind: str  # exact | name | split | charges | excluded | duplicate | no_match | short
    ledger: list = field(default_factory=list)
    detail: str = ""
    charge: int = 0


def match_line(b: Bank, open_: dict[str, Ledger], matched_today: list[tuple], rules: Rules) -> Outcome:
    """Decide one bank line. `open_` is consumed for matches; `matched_today` holds (day, narration, amount)."""
    for k in rules.exclude:
        if k.lower() in b.narration.lower():
            return Outcome(b.id, "excluded", "excluded", detail=f"Excluded: mentions {k}")
    if (b.day, b.narration, b.amount) in matched_today:
        return Outcome(b.id, "exception", "duplicate", detail="Same payee, amount and day as a payment already "
                                                              "matched. Possible duplicate payment: check with the bank.")
    payee = _payee(b.narration)
    vendor = _vendor_for(payee, rules)
    m = re.search(r"INV-\d+", b.narration)
    if m and m.group(0) in open_ and open_[m.group(0)].amount == b.amount:
        x = open_[m.group(0)]
        if vendor and vendor != x.vendor:
            return Outcome(b.id, "exception", "no_match", detail=f"The narration quotes {x.id}, which is {x.vendor}'s, "
                                                                  f"but the payee is {vendor}. Check before matching.")
        open_.pop(x.id)
        return Outcome(b.id, "matched", "exact", [x.id], f"{x.vendor} {x.id}")
    near = [x for x in open_.values() if abs((x.due - b.day).days) <= 5]
    if vendor:
        same = [x for x in near if x.vendor == vendor and x.amount == b.amount]
        if len(same) > 1:
            return Outcome(b.id, "exception", "no_match", detail=f"{len(same)} open {vendor} invoices have this amount "
                                                                  f"({', '.join(x.id for x in same)}). Pick the right one.")
        if same:
            x = open_.pop(same[0].id)
            return Outcome(b.id, "matched", "name", [x.id], f"{x.vendor} {x.id} by name and amount")
        mine = [x for x in open_.values() if x.vendor == vendor]
        for i, a in enumerate(mine):
            for c in mine[i + 1:]:
                if a.amount + c.amount == b.amount:
                    open_.pop(a.id), open_.pop(c.id)
                    return Outcome(b.id, "matched", "split", [a.id, c.id], f"{vendor} {a.id} + {c.id}")
        short = [x for x in near if x.vendor == vendor and 0 < x.amount - b.amount <= rules.tolerance]
        if short:
            x = open_.pop(short[0].id)
            return Outcome(b.id, "matched", "charges", [x.id], f"{x.vendor} {x.id}, ₹{x.amount - b.amount} bank charges",
                           charge=x.amount - b.amount)
        gap = [x for x in near if x.vendor == vendor and 0 < x.amount - b.amount <= 500]
        if gap:
            return Outcome(b.id, "exception", "short", detail=f"₹{gap[0].amount - b.amount} short of {vendor} "
                                                               f"{gap[0].id}. Bank charges? No tolerance is allowed yet.")
    by_amount = [x for x in near if x.amount == b.amount]
    if payee and by_amount:
        x = by_amount[0]
        return Outcome(b.id, "exception", "no_match", detail=f"Amount matches {x.vendor} {x.id}, but the bank shows "
                                                              f"\"{payee}\", which isn't a known name for that vendor.")
    return Outcome(b.id, "exception", "no_match", detail="No open entry matches this line.")


def inr(v: int) -> str:
    s = str(abs(int(v)))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1])
        s = f"{head},{tail}"
    return ("-" if v < 0 else "") + "₹" + s
