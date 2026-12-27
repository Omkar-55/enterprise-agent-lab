#!/usr/bin/env python3
"""Regenerate the synthetic example data used by the skills' examples/ folders.

All names, companies and numbers are invented. Run from agent_skills/:
    python3 harness/make_fixtures.py
"""
import csv
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "skills"


def write_statement(path, txns, opening):
    txns.sort(key=lambda t: t[0])
    bal = opening
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Txn Date", "Narration", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"])
        for d, narr, dr, cr in txns:
            bal = round(bal - dr + cr, 2)
            w.writerow([d.strftime("%d/%m/%Y"), narr, f"{dr:.2f}" if dr else "", f"{cr:.2f}" if cr else "", f"{bal:.2f}"])


def months(start, n):
    y, m = start
    for _ in range(n):
        yield y, m
        m += 1
        if m == 13:
            y, m = y + 1, 1


def salaried():
    rnd = random.Random(7)
    t = []
    for y, m in months((2026, 6), 6):
        mon = date(y, m, 1).strftime("%b").upper()
        t.append((date(y, m, 1), f"NEFT-NORTHWIND ANALYTICS PVT LTD-SALARY {mon}", 0, 142500.0))
        t.append((date(y, m, 5), "ACH D-HOMEFIRST HOUSING FIN-EMI 88213", 31200.0, 0))
        t.append((date(y, m, 7), "NACH-CARLOAN BANKCO-EMI", 11850.0, 0))
        t.append((date(y, m, 3), "UPI-RENT-LANDLORD PRAKASH", 28000.0, 0))
        t.append((date(y, m, 10), "SI-MUTUAL FUND SIP", 10000.0, 0))
        for k in range(9):
            day = rnd.randint(2, 28)
            t.append((date(y, m, day), f"UPI-GROCERY MART-{rnd.randint(1000,9999)}", round(rnd.uniform(400, 4200), 2), 0))
        t.append((date(y, m, 15), "BIL-ELECTRICITY BESCOM", round(rnd.uniform(1400, 2600), 2), 0))
        t.append((date(y, m, 20), "POS-FUEL STATION", round(rnd.uniform(2500, 4500), 2), 0))
    t.append((date(2026, 9, 18), "IMPS-REFUND-ONLINE STORE", 0, 2349.0))
    write_statement(ROOT / "bank-statement-underwriting/examples/salaried_statement.csv", t, 185000.0)


def stressed():
    rnd = random.Random(11)
    t = []
    for i, (y, m) in enumerate(months((2026, 6), 6)):
        # Irregular business receipts, partly cash
        for k in range(6):
            day = rnd.randint(1, 28)
            t.append((date(y, m, day), f"UPI-CUSTOMER {rnd.randint(100,999)}-PAYMENT", 0, round(rnd.uniform(6000, 22000), 2)))
        for k in range(3):
            day = rnd.randint(1, 28)
            t.append((date(y, m, day), "CASH DEP-BRANCH KORAMANGALA", 0, round(rnd.uniform(15000, 30000), 2)))
        t.append((date(y, m, 2), "ACH D-QUICKCAP NBFC-BUSINESS LOAN EMI", 24500.0, 0))
        t.append((date(y, m, 9), "NACH-SWIFTPAY FINANCE-EMI", 18200.0, 0))
        t.append((date(y, m, 4), "NEFT-SHOP RENT-SRI LAKSHMI ESTATES", 22000.0, 0))
        t.append((date(y, m, 25), "NEFT-SUPPLIER WHOLESALE TEXTILES", round(rnd.uniform(30000, 52000), 2), 0))
    t.append((date(2026, 8, 9), "NACH RTN-SWIFTPAY FINANCE-INSUFFICIENT FUNDS", 0, 18200.0))
    t.append((date(2026, 8, 10), "NACH RTN CHG", 590.0, 0))
    t.append((date(2026, 10, 2), "ACH D RETURN-QUICKCAP NBFC-INSUFF BAL", 0, 24500.0))
    t.append((date(2026, 10, 3), "ACH RTN CHG", 590.0, 0))
    t.append((date(2026, 11, 14), "RTGS-PRIYA ENTERPRISES", 0, 450000.0))
    write_statement(ROOT / "bank-statement-underwriting/examples/stressed_msme_statement.csv", t, 42000.0)


if __name__ == "__main__":
    salaried()
    stressed()
    print("fixtures written")
