"""Mock dealership systems for a fictional service centre: vehicles, rate card, bays, technicians, bookings."""

from __future__ import annotations

import copy
import os
from dataclasses import dataclass, field
from datetime import date

CENTRE = "Northstar Motors Service, Whitefield"
TODAY = date.fromisoformat(os.getenv("DEMO_TODAY", "2026-12-29"))  # a Tuesday
OPEN_HOUR, CLOSE_HOUR = 9, 18
CLOSED_DAYS = {6}                      # Sunday
HOLIDAYS = {date(2027, 1, 1)}          # New Year's Day
PICKUP_PINS = {"560066", "560037", "560048", "560016", "560067"}   # pickup and drop zone
FREE_CANCEL_HOURS = 4

# Each job: minutes, bay type, required technician skill, labour price (rupees)
SERVICES = {
    "periodic_service": {"label": "periodic service", "minutes": 150, "bay": "general", "skill": "general", "price": 3200, "parts_estimate": 2800},
    "brake_inspection": {"label": "brake inspection", "minutes": 60, "bay": "general", "skill": "general", "price": 900, "parts_estimate": 0},
    "ac_service": {"label": "AC service", "minutes": 90, "bay": "general", "skill": "ac", "price": 1800, "parts_estimate": 1200},
    "wheel_alignment": {"label": "wheel alignment and balancing", "minutes": 60, "bay": "alignment", "skill": "alignment", "price": 1100, "parts_estimate": 0},
    "ev_battery_check": {"label": "EV battery health check", "minutes": 120, "bay": "ev", "skill": "ev", "price": 1500, "parts_estimate": 0},
}
BAY_RANK = {"general": 0, "alignment": 1, "ev": 2}

BAYS = {"G1": "general", "G2": "general", "G3": "general", "AL1": "alignment", "EV1": "ev"}
TECHS = {
    "T1": {"name": "Ramesh", "skills": {"general", "alignment"}},
    "T2": {"name": "Sunita", "skills": {"general", "ac"}},
    "T3": {"name": "Imran", "skills": {"general", "ev"}},
    "T4": {"name": "Joseph", "skills": {"general"}},
}

_VEHICLES = {
    "KA03MX4521": {"owner": "Anil Kumar", "phone": "+91 98450 11001", "model": "Stratus 1.5 petrol", "fuel": "petrol",
                   "km": 19850, "free_services_left": 1, "warranty_until": "2027-08-31", "pin": "560066"},
    "KA51EV0088": {"owner": "Divya Shetty", "phone": "+91 99000 11002", "model": "Volta EV", "fuel": "ev",
                   "km": 12400, "free_services_left": 0, "warranty_until": "2029-03-31", "pin": "560037"},
    "KA01AB7744": {"owner": "Prakash Rao", "phone": "+91 90080 11003", "model": "Terrain 2.0 diesel", "fuel": "diesel",
                   "km": 68200, "free_services_left": 0, "warranty_until": "2025-06-30", "pin": "562125"},
}

# Existing bookings: Saturday Jan 2 is fully booked on the general bays in the morning.
_BOOKINGS = [
    {"booking_id": "BK-9001", "reg": "KA05ZZ1111", "bay": "G1", "tech": "T1", "start": "2027-01-02T09:00", "end": "2027-01-02T13:00", "services": ["periodic_service"]},
    {"booking_id": "BK-9002", "reg": "KA05ZZ2222", "bay": "G2", "tech": "T2", "start": "2027-01-02T09:00", "end": "2027-01-02T13:00", "services": ["periodic_service"]},
    {"booking_id": "BK-9003", "reg": "KA05ZZ3333", "bay": "G3", "tech": "T4", "start": "2027-01-02T09:00", "end": "2027-01-02T13:00", "services": ["periodic_service"]},
    {"booking_id": "BK-9004", "reg": "KA03MX4521", "bay": "G1", "tech": "T2", "start": "2026-12-30T14:00", "end": "2026-12-30T15:30", "services": ["ac_service"]},
]


@dataclass
class Shop:
    vehicles: dict = field(default_factory=lambda: copy.deepcopy(_VEHICLES))
    bookings: list = field(default_factory=lambda: copy.deepcopy(_BOOKINGS))
    handoffs: list = field(default_factory=list)
