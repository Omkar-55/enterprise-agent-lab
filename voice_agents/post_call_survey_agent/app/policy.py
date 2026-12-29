"""Pre-dial gate: decides whether a customer may be surveyed at all. The agent never decides this."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from .data import COOLDOWN_DAYS, MAX_ATTEMPTS, SURVEY_HOURS


def can_survey(c: dict, now: datetime) -> tuple[bool, str]:
    """(allowed, reason), most serious reason first."""
    if c["opted_out"]:
        return False, "Customer opted out of surveys"
    if c["open_complaint"]:
        return False, "Open complaint: the complaint owner talks to them, not a survey"
    if c["job_status"] != "closed":
        return False, f"Job not closed ({c['job_status']})"
    if c["last_surveyed"]:
        days = (now.date() - date.fromisoformat(c["last_surveyed"])).days
        if days < COOLDOWN_DAYS:
            return False, f"Surveyed {days} days ago (cooldown {COOLDOWN_DAYS} days)"
    if c["attempts"] >= MAX_ATTEMPTS:
        return False, f"Attempt limit reached ({MAX_ATTEMPTS})"
    local = now.astimezone(ZoneInfo(c["tz"]))
    if not SURVEY_HOURS[0] <= local.hour < SURVEY_HOURS[1]:
        return False, f"Outside survey hours ({local:%H:%M} local)"
    return True, "OK to call"


def plan(contacts: dict, now: datetime) -> list[dict]:
    rows = []
    for job, c in sorted(contacts.items()):
        ok, why = can_survey(c, now)
        rows.append({"job_id": job, "name": c["name"], "eligible": ok, "reason": why,
                     "local_time": f"{now.astimezone(ZoneInfo(c['tz'])):%H:%M}"})
    return rows
