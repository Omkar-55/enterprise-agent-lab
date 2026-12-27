"""Seed data for the mock 'LedgerLine AP' portal. Every company here is fictional."""

VENDORS = [
    {"id": "V1001", "name": "Brightline Packaging Pvt Ltd", "tax_id": "29ABCPB1234K1Z5", "terms": "Net 30"},
    {"id": "V1002", "name": "Coastal Cold Chain Logistics", "tax_id": "27AACCC9876L1Z2", "terms": "Net 45"},
    {"id": "V1003", "name": "Meridian Office Supplies", "tax_id": "07AAGFM4455Q1Z9", "terms": "Net 15"},
    {"id": "V1004", "name": "Kestrel Facility Services", "tax_id": "33AAKFK2211R1Z4", "terms": "Net 30"},
    {"id": "V1005", "name": "Orchid Print & Labels LLP", "tax_id": "24AAOFO7788M1Z1", "terms": "Net 30"},
]

# Already posted before today's batch, so a re-sent invoice is caught as a duplicate.
POSTED = [
    {
        "doc_no": "AP-26-000117",
        "vendor_id": "V1001",
        "invoice_number": "INV-BP-4380",
        "invoice_date": "02/12/2026",
        "currency": "INR",
        "total": 41300.00,
    }
]

USERS = {"apclerk": "demo-only-password"}
