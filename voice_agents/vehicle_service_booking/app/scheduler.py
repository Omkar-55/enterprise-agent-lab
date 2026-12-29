"""Slot finding with real constraints: bay type, technician skills, opening hours, existing bookings.

A visit needs one bay of the most specialised type its jobs require (EV > alignment > general)
and one technician who has every skill the jobs need, both free for the whole duration.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from .data import BAY_RANK, BAYS, CLOSE_HOUR, CLOSED_DAYS, HOLIDAYS, OPEN_HOUR, SERVICES, TECHS

STEP = timedelta(minutes=30)


def requirements(services: list[str]) -> dict:
    unknown = [s for s in services if s not in SERVICES]
    if unknown:
        raise ValueError(f"Unknown services: {unknown}")
    minutes = sum(SERVICES[s]["minutes"] for s in services)
    bay = max((SERVICES[s]["bay"] for s in services), key=lambda b: BAY_RANK[b])
    skills = {SERVICES[s]["skill"] for s in services}
    return {"minutes": minutes, "bay": bay, "skills": skills}


def _busy(bookings: list, key: str, who: str, start: datetime, end: datetime) -> bool:
    for b in bookings:
        if b[key] == who and b.get("status", "booked") == "booked":
            bs, be = datetime.fromisoformat(b["start"]), datetime.fromisoformat(b["end"])
            if bs < end and start < be:
                return True
    return False


def is_open(d: date) -> bool:
    return d.weekday() not in CLOSED_DAYS and d not in HOLIDAYS


def find_slots(services: list[str], bookings: list, start_day: date, part: str | None = None,
               days: int = 7, limit: int = 3, earliest: datetime | None = None) -> list[dict]:
    """First `limit` feasible start times, at most two per day so callers get a real choice."""
    req = requirements(services)
    dur = timedelta(minutes=req["minutes"])
    bays = [b for b, t in BAYS.items() if t == req["bay"]]
    techs = [t for t, v in TECHS.items() if req["skills"] <= v["skills"]]
    out = []
    for offset in range(days):
        d = start_day + timedelta(days=offset)
        if not is_open(d):
            continue
        per_day = 0
        t = datetime.combine(d, time(OPEN_HOUR))
        close = datetime.combine(d, time(CLOSE_HOUR))
        while t + dur <= close and per_day < 2 and len(out) < limit:
            if earliest and t < earliest:
                t += STEP
                continue
            if part == "morning" and t.hour >= 12 or part == "afternoon" and t.hour < 12:
                t += STEP
                continue
            bay = next((b for b in bays if not _busy(bookings, "bay", b, t, t + dur)), None)
            tech = next((x for x in techs if not _busy(bookings, "tech", x, t, t + dur)), None)
            if bay and tech:
                out.append({"slot_id": f"{t:%Y%m%d%H%M}-{bay}-{tech}", "start": t.isoformat(timespec="minutes"),
                            "end": (t + dur).isoformat(timespec="minutes"), "bay": bay, "tech": tech,
                            "technician": TECHS[tech]["name"]})
                per_day += 1
                t += timedelta(hours=2)  # spread the options out
                continue
            t += STEP
        if len(out) >= limit:
            break
    return out


def slot_still_free(slot_id: str, services: list[str], bookings: list) -> dict | None:
    """Re-check a slot at booking time; someone else may have taken it since it was offered."""
    stamp, bay, tech = slot_id.split("-")
    start = datetime.strptime(stamp, "%Y%m%d%H%M")
    req = requirements(services)
    if BAYS.get(bay) != req["bay"] or tech not in TECHS or not req["skills"] <= TECHS[tech]["skills"]:
        return None
    end = start + timedelta(minutes=req["minutes"])
    if not is_open(start.date()) or start.hour < OPEN_HOUR or end > datetime.combine(start.date(), time(CLOSE_HOUR)):
        return None
    if _busy(bookings, "bay", bay, start, end) or _busy(bookings, "tech", tech, start, end):
        return None
    return {"start": start.isoformat(timespec="minutes"), "end": end.isoformat(timespec="minutes"), "bay": bay, "tech": tech}
