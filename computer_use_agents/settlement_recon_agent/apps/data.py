"""Synthetic settlement and bank data with four planted breaks. All names are fictional.

Gateway (PayFlow) settles card/UPI collections to the merchant's bank account the next day (T+1).
Planted for 15-21 Dec 2026:
- S-1003  credited on T+2 instead of T+1          -> timing difference (information, not a break)
- S-1007  never credited                           -> missing credit
- S-1011  credited 450.00 short                    -> amount mismatch
- one bank credit no settlement explains           -> unexplained credit
Rows outside the window (14 Dec, 22 Dec) are there to check the agent uses the date filter.
"""

from __future__ import annotations

from datetime import date, timedelta

MERCHANT = "Halcyon Retail Pvt Ltd"
ACCOUNT = "50200041127733"

_GROSS = [
    ("S-0998", date(2026, 12, 14), 23_400.00),
    ("S-1001", date(2026, 12, 15), 52_000.00),
    ("S-1002", date(2026, 12, 15), 18_400.00),
    ("S-1003", date(2026, 12, 16), 74_250.00),
    ("S-1004", date(2026, 12, 16), 9_999.00),
    ("S-1005", date(2026, 12, 17), 120_500.00),
    ("S-1006", date(2026, 12, 17), 33_120.00),
    ("S-1007", date(2026, 12, 18), 49_374.00),
    ("S-1008", date(2026, 12, 18), 61_000.00),
    ("S-1009", date(2026, 12, 19), 27_800.00),
    ("S-1010", date(2026, 12, 19), 15_250.00),
    ("S-1011", date(2026, 12, 20), 32_214.00),
    ("S-1012", date(2026, 12, 20), 88_640.00),
    ("S-1013", date(2026, 12, 21), 41_000.00),
    ("S-1014", date(2026, 12, 22), 19_990.00),
]


def _fees(gross: float) -> float:
    return round(gross * 0.02 * 1.18, 2)  # 2% MDR + 18% GST on the fee


SETTLEMENTS = [
    {
        "id": sid,
        "date": d,
        "gross": gross,
        "fees": _fees(gross),
        "net": round(gross - _fees(gross), 2),
        "utr": f"PFLW{26121000 + int(sid[2:]):08d}",
        "status": "Settled",
    }
    for sid, d, gross in _GROSS
]

UNEXPLAINED = {"date": date(2026, 12, 19), "desc": "NEFT CR UNKNOWN REMITTER", "utr": "SBIN426353981744", "credit": 12_500.00}


def _bank_lines() -> list[dict]:
    lines: list[dict] = []
    for s in SETTLEMENTS:
        if s["id"] == "S-1007":
            continue
        lag = 2 if s["id"] == "S-1003" else 1
        credit = round(s["net"] - 450.00, 2) if s["id"] == "S-1011" else s["net"]
        lines.append({"date": s["date"] + timedelta(days=lag), "desc": f"NEFT CR PAYFLOW SETTLEMENT {s['utr']}", "utr": s["utr"], "debit": 0.0, "credit": credit})
    lines.append({**UNEXPLAINED, "debit": 0.0})
    # ordinary account activity
    lines += [
        {"date": date(2026, 12, 15), "desc": "IMPS DR LANDLORD RENT DEC", "utr": "IMPS535112098812", "debit": 185_000.00, "credit": 0.0},
        {"date": date(2026, 12, 17), "desc": "ACH DR ELECTRICITY BESCOM", "utr": "ACH000981233", "debit": 21_440.00, "credit": 0.0},
        {"date": date(2026, 12, 20), "desc": "NEFT DR VENDOR BRIGHTLINE PKG", "utr": "HDFCN52354411298", "debit": 93_692.00, "credit": 0.0},
    ]
    lines.sort(key=lambda l: (l["date"], l["desc"]))
    balance = 412_806.55
    for l in lines:
        balance = round(balance + l["credit"] - l["debit"], 2)
        l["balance"] = balance
    return lines


BANK_LINES = _bank_lines()
