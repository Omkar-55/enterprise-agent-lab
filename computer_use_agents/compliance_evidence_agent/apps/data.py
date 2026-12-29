"""Security settings and users of two fictional SaaS admin consoles at Northvale Logistics.

Planted (as of 29 Dec 2026): Relay Chat has optional two-factor, 10-character passwords, 90-day audit logs
and four admins; Nimbus Drive signs idle sessions out after 60 minutes and has one active account last used
on 2 Aug 2026. Everything else meets the standard.
"""

from __future__ import annotations

from copy import deepcopy

D = "northvale.example"

NIMBUS_SETTINGS = {"mfa": "Required for all users", "password_min_length": "12", "idle_timeout_minutes": "60",
                   "audit_retention_days": "365 days", "public_links": "Off"}
NIMBUS_USERS = [
    {"name": "Asha Kulkarni", "email": f"asha.k@{D}", "role": "Admin", "last": "2026-12-28", "status": "Active"},
    {"name": "Tom Varghese", "email": f"tom.v@{D}", "role": "Admin", "last": "2026-12-22", "status": "Active"},
    {"name": "Lina Gomes", "email": f"lina.g@{D}", "role": "User", "last": "2026-12-27", "status": "Active"},
    {"name": "Harish Rao", "email": f"harish.r@{D}", "role": "User", "last": "2026-08-02", "status": "Active"},
    {"name": "Nadia Khan", "email": f"nadia.k@{D}", "role": "User", "last": "2026-12-19", "status": "Active"},
    {"name": "Old Scanner Account", "email": f"scanner@{D}", "role": "User", "last": "2025-11-03", "status": "Suspended"},
]

RELAY_SETTINGS = {"mfa": "Optional", "password_min_length": "10 characters", "idle_timeout_minutes": "30 minutes",
                  "audit_retention_days": "90 days"}
RELAY_MEMBERS = [
    {"name": "Asha Kulkarni", "email": f"asha.k@{D}", "role": "Admin", "last": "28 Dec 2026", "status": "Active"},
    {"name": "Tom Varghese", "email": f"tom.v@{D}", "role": "Admin", "last": "23 Dec 2026", "status": "Active"},
    {"name": "Lina Gomes", "email": f"lina.g@{D}", "role": "Admin", "last": "27 Dec 2026", "status": "Active"},
    {"name": "Nadia Khan", "email": f"nadia.k@{D}", "role": "Admin", "last": "20 Dec 2026", "status": "Active"},
    {"name": "Ravi Shetty", "email": f"ravi.s@{D}", "role": "Member", "last": "29 Dec 2026", "status": "Active"},
]


def fresh() -> dict:
    return deepcopy({"nimbus": (NIMBUS_SETTINGS, NIMBUS_USERS), "relay": (RELAY_SETTINGS, RELAY_MEMBERS)})
