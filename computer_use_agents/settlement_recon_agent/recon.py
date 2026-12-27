"""Reconcile gateway settlements against bank credits. Plain code: no model decides whether money matched.

Matching, in order:
1. bank reference (UTR) equal to the settlement's UTR
2. otherwise, a PayFlow credit with the same amount within `max_lag_days` of the settlement date

Outcomes per settlement in the period: matched, timing_difference (credited, but not on T+1),
amount_mismatch, missing_credit. Bank credits that no settlement explains: unexplained_credit.
Credits that belong to a settlement just outside the period: adjacent_period (information).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime

from pydantic import BaseModel, field_validator


def parse_date(value: str | date) -> date:
    if isinstance(value, date):
        return value
    for fmt in ("%d/%m/%Y", "%d %b %Y", "%Y-%m-%d", "%d-%b-%Y"):
        try:
            return datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unrecognised date {value!r}")


def parse_amount(value: str | float | int | None) -> float:
    if value in (None, ""):
        return 0.0
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    return round(float(str(value).replace(",", "").replace("₹", "").strip() or 0), 2)


class Settlement(BaseModel):
    id: str
    date: date
    gross: float
    fees: float
    net: float
    utr: str
    status: str = "Settled"

    @field_validator("date", mode="before")
    @classmethod
    def _date(cls, v):
        return parse_date(v)

    @field_validator("gross", "fees", "net", mode="before")
    @classmethod
    def _amount(cls, v):
        return parse_amount(v)


class BankLine(BaseModel):
    date: date
    desc: str
    utr: str
    debit: float = 0.0
    credit: float = 0.0

    @field_validator("date", mode="before")
    @classmethod
    def _date(cls, v):
        return parse_date(v)

    @field_validator("debit", "credit", mode="before")
    @classmethod
    def _amount(cls, v):
        return parse_amount(v)


@dataclass
class Item:
    kind: str
    settlement_id: str | None
    utr: str | None
    expected: float
    credited: float
    settled_on: date | None
    credited_on: date | None
    note: str = ""

    @property
    def difference(self) -> float:
        return round(self.credited - self.expected, 2)


@dataclass
class Recon:
    period: tuple[date, date]
    items: list[Item] = field(default_factory=list)

    def of(self, kind: str) -> list[Item]:
        return [i for i in self.items if i.kind == kind]

    @property
    def breaks(self) -> list[Item]:
        return [i for i in self.items if i.kind in ("missing_credit", "amount_mismatch", "unexplained_credit")]

    def totals(self) -> dict[str, float]:
        in_period = [i for i in self.items if i.settlement_id and i.kind != "adjacent_period"]
        return {
            "expected_net": round(sum(i.expected for i in in_period), 2),
            "credited": round(sum(i.credited for i in in_period), 2),
            "unexplained": round(sum(i.credited for i in self.of("unexplained_credit")), 2),
        }

    def as_rows(self) -> list[dict]:
        return [{**asdict(i), "difference": i.difference} for i in self.items]


def reconcile(settlements: list[Settlement], bank: list[BankLine], start: date, end: date,
              expected_lag_days: int = 1, max_lag_days: int = 3) -> Recon:
    recon = Recon(period=(start, end))
    credits = [b for b in bank if b.credit > 0]
    used: set[int] = set()

    def take(pred) -> BankLine | None:
        for n, b in enumerate(credits):
            if n not in used and pred(b):
                used.add(n)
                return b
        return None

    by_id = {s.id: s for s in settlements}
    ordered = sorted(by_id.values(), key=lambda s: (s.date, s.id))
    for s in ordered:
        hit = take(lambda b: b.utr == s.utr) or take(
            lambda b: "PAYFLOW" in b.desc.upper() and abs(b.credit - s.net) < 0.005 and 0 <= (b.date - s.date).days <= max_lag_days
        )
        in_period = start <= s.date <= end
        if not in_period:
            if hit:
                recon.items.append(Item("adjacent_period", s.id, s.utr, s.net, hit.credit, s.date, hit.date, "Settlement outside the period"))
            continue
        if hit is None:
            recon.items.append(Item("missing_credit", s.id, s.utr, s.net, 0.0, s.date, None,
                                    f"Marked {s.status} by the gateway, no credit in the bank statement"))
            continue
        lag = (hit.date - s.date).days
        if abs(hit.credit - s.net) >= 0.005:
            recon.items.append(Item("amount_mismatch", s.id, s.utr, s.net, hit.credit, s.date, hit.date,
                                    f"Credited {hit.credit - s.net:+,.2f} against the net payout"))
        elif lag != expected_lag_days:
            recon.items.append(Item("timing_difference", s.id, s.utr, s.net, hit.credit, s.date, hit.date,
                                    f"Credited on T+{lag}, expected T+{expected_lag_days}"))
        else:
            recon.items.append(Item("matched", s.id, s.utr, s.net, hit.credit, s.date, hit.date))

    window_end = date.fromordinal(end.toordinal() + max_lag_days)
    for n, b in enumerate(credits):
        if n not in used and start <= b.date <= window_end:
            recon.items.append(Item("unexplained_credit", None, b.utr, 0.0, b.credit, None, b.date, b.desc))
    return recon
