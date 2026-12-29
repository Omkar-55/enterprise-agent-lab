"""Customer accounts in a fictional CRM at Sable Tools, after two years of reps creating records by hand.

Planted:
- ACC-1002 / ACC-1009: the same company (same GSTIN and domain), name written two ways. Merge.
- ACC-1004 / ACC-1011: same domain and the same name once "LLP" and spacing are ignored, no GSTIN on one. Merge; ACC-1011 has the newer phone.
- ACC-1006 / ACC-1012: "Sunrise Foods" twice, but different GSTINs, cities and domains. Not a duplicate.
- ACC-1007 / ACC-1013: same GSTIN and domain, different account owners with open deals on both. Merge needs
  the owners to agree, so it waits for approval with that conflict shown.
- ACC-1014: "DELTA POLYMERS PVT LTD" again, but its GSTIN differs from ACC-1007's. Never merge on name alone.
"""

from __future__ import annotations

from copy import deepcopy

FIELDS = ["name", "gstin", "domain", "phone", "city", "owner", "open_opps", "created", "updated"]

ACCOUNTS = [
    {"id": "ACC-1001", "name": "Kaveri Agro Equipments", "gstin": "29AAKCK1122M1Z4", "domain": "kaveriagro.example", "phone": "080 4112 2201", "city": "Bengaluru", "owner": "Arjun", "open_opps": 1, "created": "2024-03-11", "updated": "2026-11-02"},
    {"id": "ACC-1002", "name": "Acme Engineering Pvt Ltd", "gstin": "27AACCA4567H1Z2", "domain": "acme-eng.example", "phone": "020 2765 4400", "city": "Pune", "owner": "Neha", "open_opps": 2, "created": "2024-05-20", "updated": "2026-12-01"},
    {"id": "ACC-1003", "name": "Pioneer Castings", "gstin": "24AABCP7788Q1Z9", "domain": "pioneercast.example", "phone": "079 2655 1020", "city": "Ahmedabad", "owner": "Arjun", "open_opps": 0, "created": "2024-07-02", "updated": "2026-06-18"},
    {"id": "ACC-1004", "name": "Bluewave Logistics", "gstin": "33AAFFB2210K1Z1", "domain": "bluewave.example", "phone": "044 4300 1188", "city": "Chennai", "owner": "Farah", "open_opps": 1, "created": "2024-08-14", "updated": "2026-04-09"},
    {"id": "ACC-1005", "name": "Indigo Textiles", "gstin": "33AACCI9087L1Z3", "domain": "indigotex.example", "phone": "0422 455 9000", "city": "Coimbatore", "owner": "Farah", "open_opps": 0, "created": "2025-01-09", "updated": "2026-10-30"},
    {"id": "ACC-1006", "name": "Sunrise Foods", "gstin": "27AAJFS3344P1Z6", "domain": "sunrisefoods.example", "phone": "020 6610 2200", "city": "Pune", "owner": "Neha", "open_opps": 1, "created": "2025-02-17", "updated": "2026-12-12"},
    {"id": "ACC-1007", "name": "Delta Polymers", "gstin": "29AADCD5566R1Z8", "domain": "deltapoly.example", "phone": "080 2839 7700", "city": "Bengaluru", "owner": "Arjun", "open_opps": 1, "created": "2025-03-03", "updated": "2026-12-15"},
    {"id": "ACC-1008", "name": "Harbor Marine Supplies", "gstin": "32AAHCH6655N1Z5", "domain": "harbormarine.example", "phone": "0484 266 3300", "city": "Kochi", "owner": "Farah", "open_opps": 0, "created": "2025-05-22", "updated": "2026-09-01"},
    {"id": "ACC-1009", "name": "ACME Engineering Private Limited", "gstin": "27AACCA4567H1Z2", "domain": "acme-eng.example", "phone": "", "city": "Pune", "owner": "Neha", "open_opps": 0, "created": "2025-09-30", "updated": "2026-02-14"},
    {"id": "ACC-1010", "name": "Northstar Pumps", "gstin": "06AABCN1234D1Z7", "domain": "northstarpumps.example", "phone": "0124 470 8800", "city": "Gurugram", "owner": "Arjun", "open_opps": 2, "created": "2025-10-12", "updated": "2026-12-20"},
    {"id": "ACC-1011", "name": "Blue Wave Logistics LLP", "gstin": "", "domain": "bluewave.example", "phone": "044 4300 1199", "city": "Chennai", "owner": "Farah", "open_opps": 0, "created": "2026-01-25", "updated": "2026-11-28"},
    {"id": "ACC-1012", "name": "Sunrise Foods", "gstin": "33AAJFS9900Q1Z2", "domain": "sunrise-chennai.example", "phone": "044 2811 5000", "city": "Chennai", "owner": "Farah", "open_opps": 1, "created": "2026-03-08", "updated": "2026-12-03"},
    {"id": "ACC-1013", "name": "Delta Polymers Pvt Ltd", "gstin": "29AADCD5566R1Z8", "domain": "deltapoly.example", "phone": "080 2839 7700", "city": "Bengaluru", "owner": "Neha", "open_opps": 1, "created": "2026-06-19", "updated": "2026-12-18"},
    {"id": "ACC-1014", "name": "DELTA POLYMERS PVT LTD", "gstin": "24AADCD1100T1Z3", "domain": "deltapolymers-guj.example", "phone": "0265 233 4400", "city": "Vadodara", "owner": "Arjun", "open_opps": 0, "created": "2026-08-01", "updated": "2026-08-01"},
]


def fresh() -> list[dict]:
    return deepcopy(ACCOUNTS)
