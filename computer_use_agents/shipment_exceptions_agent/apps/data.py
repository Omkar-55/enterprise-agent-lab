"""Tracking data at two fictional carriers for shipments sent by a fictional distributor, as of 29 Dec 2026.

Planted against orders.csv: one delivered on time, one delivered a day late (Gold customer), one whose carrier
date is past the promise, one stuck on an incomplete address, one with no scan for four days, one held at
customs for an invoice copy, one out for delivery on its due day, and one label the carrier never picked up.
"""

from __future__ import annotations

SWIFTLINE = {
    "SW1001": {"status": "Delivered", "eta": "", "delivered": "27 Dec 2026", "events": [
        ("27 Dec 2026 11:20", "Bengaluru", "Delivered, signed by R. Iyer"), ("27 Dec 2026 08:05", "Bengaluru", "Out for delivery"),
        ("26 Dec 2026 21:40", "Hosur hub", "In transit")]},
    "SW1002": {"status": "In transit", "eta": "02 Jan 2027", "delivered": "", "events": [
        ("28 Dec 2026 23:10", "Nagpur hub", "In transit, delayed by line-haul congestion"), ("27 Dec 2026 19:00", "Pune", "Picked up")]},
    "SW1003": {"status": "Exception", "eta": "", "delivered": "", "events": [
        ("28 Dec 2026 15:35", "Chennai", "Delivery exception: address incomplete, building number missing"),
        ("28 Dec 2026 09:10", "Chennai", "Out for delivery"), ("27 Dec 2026 06:30", "Chennai hub", "Arrived at hub")]},
    "SW1004": {"status": "In transit", "eta": "29 Dec 2026", "delivered": "", "events": [
        ("25 Dec 2026 18:40", "Vijayawada hub", "In transit"), ("24 Dec 2026 12:00", "Hyderabad", "Picked up")]},
}

COASTAL = {
    "CC77001": {"status": "Delivered", "last": "28 Dec 2026 14:02", "where": "Kochi", "eta": "", "delivered": "28 Dec 2026",
                "remark": "Delivered to reception"},
    "CC77002": {"status": "Held", "last": "28 Dec 2026 10:15", "where": "Chennai port customs", "eta": "", "delivered": "",
                "remark": "Held at customs: commercial invoice copy required"},
    "CC77003": {"status": "Out for delivery", "last": "29 Dec 2026 07:50", "where": "Mysuru", "eta": "29 Dec 2026", "delivered": "",
                "remark": "With courier"},
}
