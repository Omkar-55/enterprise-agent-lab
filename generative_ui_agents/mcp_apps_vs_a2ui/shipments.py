"""Shipments and delivery rules for a parcel carrier (fictional data).

Both UIs in this demo, the MCP App and the A2UI surface, show the same data
from the same MCP tools. Only the way the UI travels differs.
"""

from __future__ import annotations

import copy
from datetime import date, timedelta

TODAY = date(2026, 12, 28)
SLOTS = {"morning": "9 AM to 1 PM", "afternoon": "1 PM to 5 PM", "evening": "5 PM to 9 PM"}

PICKUP_POINTS = {
    "PP-KOR-01": "QuickBox locker, Koramangala 5th Block (24×7)",
    "PP-IND-02": "Corner store partner, Indiranagar 100 Ft Rd (8 AM to 10 PM)",
    "PP-HSR-03": "QuickBox locker, HSR Layout Sector 2 (24×7)",
}

_SHIPMENTS = {
    "AWB7781200341": {
        "awb": "AWB7781200341", "merchant": "Homestead Living", "item": "Stoneware dinner set",
        "consignee": "A. Rao", "city": "Bengaluru 560034", "cod_amount": 0,
        "status": "exception", "exception": "Delivery attempted on 27 Dec: customer not available",
        "attempts": 1, "max_attempts": 3, "promised": "2026-12-27",
        "events": [
            {"at": "2026-12-24 18:10", "where": "Bhiwandi hub", "what": "Picked up from seller"},
            {"at": "2026-12-26 06:40", "where": "Bengaluru hub", "what": "Arrived at destination hub"},
            {"at": "2026-12-27 09:15", "where": "Koramangala branch", "what": "Out for delivery"},
            {"at": "2026-12-27 13:02", "where": "Koramangala branch", "what": "Attempt 1 failed: customer not available"},
        ],
    },
    "AWB7781200977": {
        "awb": "AWB7781200977", "merchant": "UrbanKart", "item": "Wireless earbuds",
        "consignee": "R. Mehta", "city": "Bengaluru 560038", "cod_amount": 2499,
        "status": "exception", "exception": "Address incomplete: flat number missing",
        "attempts": 2, "max_attempts": 3, "promised": "2026-12-26",
        "events": [
            {"at": "2026-12-23 20:30", "where": "Gurugram hub", "what": "Picked up from seller"},
            {"at": "2026-12-25 07:05", "where": "Bengaluru hub", "what": "Arrived at destination hub"},
            {"at": "2026-12-26 11:40", "where": "Indiranagar branch", "what": "Attempt 1 failed: address incomplete"},
            {"at": "2026-12-27 12:20", "where": "Indiranagar branch", "what": "Attempt 2 failed: address incomplete"},
        ],
    },
    "AWB7781201105": {
        "awb": "AWB7781201105", "merchant": "PageTurner Books", "item": "Box of 4 books",
        "consignee": "S. Iyer", "city": "Bengaluru 560102", "cod_amount": 0,
        "status": "in_transit", "exception": "", "attempts": 0, "max_attempts": 3, "promised": "2026-12-29",
        "events": [
            {"at": "2026-12-26 16:45", "where": "Chennai hub", "what": "Picked up from seller"},
            {"at": "2026-12-28 05:30", "where": "Bengaluru hub", "what": "Arrived at destination hub"},
        ],
    },
}


class ShipmentError(ValueError):
    pass


class Store:
    """Per-process shipment state, so reschedules are visible on the next lookup."""

    def __init__(self) -> None:
        self.data = copy.deepcopy(_SHIPMENTS)

    def get(self, awb: str) -> dict:
        s = self.data.get(awb.strip().upper())
        if not s:
            raise ShipmentError(f"No shipment {awb}. Try AWB7781200341, AWB7781200977 or AWB7781201105.")
        return s

    def view(self, awb: str) -> dict:
        s = copy.deepcopy(self.get(awb))
        can_change = s["status"] in {"exception", "in_transit"} and s["attempts"] < s["max_attempts"]
        s["status_label"] = {"exception": "Needs your action", "in_transit": "On the way",
                             "rescheduled": "Rescheduled", "redirected": "Going to pickup point"}[s["status"]]
        s["can_reschedule"] = can_change
        s["dates"] = [d.isoformat() for d in delivery_dates()] if can_change else []
        s["slots"] = [{"id": k, "label": v} for k, v in SLOTS.items()]
        s["pickup_points"] = [{"id": k, "label": v} for k, v in PICKUP_POINTS.items()] if can_change else []
        s["needs_address_fix"] = "address" in s["exception"].lower()
        return s

    def reschedule(self, awb: str, day: str, slot: str, address_note: str = "") -> dict:
        s = self.get(awb)
        allowed = {d.isoformat() for d in delivery_dates()}
        if s["attempts"] >= s["max_attempts"]:
            raise ShipmentError("No delivery attempts left; the parcel is returning to the seller.")
        if day not in allowed:
            raise ShipmentError(f"Pick one of the next delivery days: {', '.join(sorted(allowed))}.")
        if slot not in SLOTS:
            raise ShipmentError("Pick a delivery slot.")
        if "address" in s["exception"].lower() and len(address_note.strip()) < 3:
            raise ShipmentError("Add the missing address detail (for example the flat number).")
        s["status"], s["promised"], s["exception"] = "rescheduled", day, ""
        s["events"].append({"at": f"{TODAY.isoformat()} now", "where": "Customer",
                            "what": f"Rescheduled to {day}, {SLOTS[slot]}"
                                    + (f" · address note: {address_note.strip()}" if address_note.strip() else "")})
        return {"ok": True, "message": f"Delivery moved to {fmt_day(day)}, {SLOTS[slot]}.", "awb": s["awb"]}

    def redirect(self, awb: str, point_id: str) -> dict:
        s = self.get(awb)
        if point_id not in PICKUP_POINTS:
            raise ShipmentError("Pick a pickup point.")
        if s["cod_amount"]:
            raise ShipmentError("Cash-on-delivery parcels can't go to a locker. Pay online or pick a home slot.")
        s["status"], s["exception"] = "redirected", ""
        s["events"].append({"at": f"{TODAY.isoformat()} now", "where": "Customer",
                            "what": f"Redirected to {PICKUP_POINTS[point_id]}"})
        return {"ok": True, "message": f"Your parcel will wait at {PICKUP_POINTS[point_id]}. "
                                       "You'll get a pickup code by SMS.", "awb": s["awb"]}


def delivery_dates(n: int = 3) -> list[date]:
    out, d = [], TODAY
    while len(out) < n:
        d += timedelta(days=1)
        if d.weekday() != 6:  # no Sunday deliveries
            out.append(d)
    return out


def fmt_day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%a} {d.day} {d:%b}"
