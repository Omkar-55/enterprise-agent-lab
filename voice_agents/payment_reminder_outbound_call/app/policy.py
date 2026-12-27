"""Pre-call compliance gate: decides whether the dialer may ring a customer at all.

The agent never gets to "decide" this. A call that shouldn't happen is never placed.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from .data import CALL_WINDOW, MAX_ATTEMPTS_PER_DAY


def local_time(tz: str, now: datetime) -> datetime:
    return now.astimezone(ZoneInfo(tz))


def in_call_window(tz: str, now: datetime) -> bool:
    h = local_time(tz, now).hour
    return CALL_WINDOW[0] <= h < CALL_WINDOW[1]


def can_call(acct: dict, now: datetime) -> tuple[bool, str]:
    """Return (allowed, reason). Checks run in order of how serious a breach would be."""
    if acct["opted_out"]:
        return False, "Customer opted out of reminder calls"
    if not acct["consent_autocall"]:
        return False, "No consent on file for automated calls"
    if not in_call_window(acct["tz"], now):
        lt = local_time(acct["tz"], now)
        return False, f"Outside calling hours ({lt:%H:%M} local, allowed {CALL_WINDOW[0]:02d}:00-{CALL_WINDOW[1]:02d}:00)"
    if acct["attempts_today"] >= MAX_ATTEMPTS_PER_DAY:
        return False, f"Daily attempt limit reached ({MAX_ATTEMPTS_PER_DAY})"
    if acct["total_due"] <= 0:
        return False, "Nothing due"
    return True, "OK to call"


def plan_campaign(accounts: dict, now: datetime) -> list[dict]:
    rows = []
    for acc_id, a in sorted(accounts.items()):
        ok, reason = can_call(a, now)
        rows.append({"account_id": acc_id, "name": a["name"], "local_time": f"{local_time(a['tz'], now):%H:%M}",
                     "tz": a["tz"], "total_due": a["total_due"], "eligible": ok, "reason": reason})
    return rows
