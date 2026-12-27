"""Fictional customers and tickets. Email domains use the reserved .example TLD."""

ACCOUNTS = [
    {"id": "A-201", "company": "Meridian Foods", "tier": "Enterprise", "arr": 4_800_000, "manager": "Neha Kulkarni",
     "renewal": "31 Mar 2027", "overdue_days": 0, "overdue_amount": 0, "contacts": ["ops@meridian-foods.example", "cto@meridian-foods.example"]},
    {"id": "A-202", "company": "Lattice Bikes", "tier": "Growth", "arr": 620_000, "manager": "Rohan Iyer",
     "renewal": "15 Aug 2027", "overdue_days": 0, "overdue_amount": 0, "contacts": ["priya@lattice-bikes.example"]},
    {"id": "A-203", "company": "Corvid Logistics", "tier": "Enterprise", "arr": 3_150_000, "manager": "Neha Kulkarni",
     "renewal": "30 Jun 2027", "overdue_days": 75, "overdue_amount": 412_000, "contacts": ["accounts@corvid-logistics.example"]},
    {"id": "A-204", "company": "Pebble Studio", "tier": "Free", "arr": 0, "manager": "-",
     "renewal": "-", "overdue_days": 0, "overdue_amount": 0, "contacts": ["hello@pebble-studio.example"]},
]

TICKETS = [
    {"id": "T-5001", "from": "ops@meridian-foods.example", "subject": "Checkout API returning 500 errors since 09:10",
     "body": "All payment calls from our app are failing with HTTP 500 since 09:10 IST. Orders are down to zero. Please treat as urgent."},
    {"id": "T-5002", "from": "priya@lattice-bikes.example", "subject": "How do I export last month's orders?",
     "body": "Hi, is there a way to download all orders from November as a CSV? Thanks, Priya"},
    {"id": "T-5003", "from": "accounts@corvid-logistics.example", "subject": "Please reverse the late fee on invoice INV-8812",
     "body": "We were charged a late fee on INV-8812. Our payment was delayed by your portal outage. Please reverse it."},
    {"id": "T-5004", "from": "sam.t@mailbox.example", "subject": "Interested in your product",
     "body": "Do you offer a discount for startups? We are a team of 5."},
]

QUEUES = ["Unassigned", "Major incidents", "Enterprise support", "Standard support", "Accounts", "Community", "Triage"]
PRIORITIES = ["-", "P1", "P2", "P3", "P4"]
SLA = {"P1": "30 minutes", "P2": "4 hours", "P3": "1 business day", "P4": "3 business days"}
