from fastapi.testclient import TestClient

from invoice_entry_agent.portal.app import create_app


def _client():
    c = TestClient(create_app())
    c.post("/login", data={"username": "apclerk", "password": "demo-only-password"})
    return c


GOOD = {
    "vendor_id": "V1003",
    "invoice_number": "T-1",
    "invoice_date": "19/12/2026",
    "currency": "INR",
    "line_1_desc": "Paper",
    "line_1_qty": "10",
    "line_1_price": "100.00",
    "tax_amount": "180.00",
    "invoice_total": "1180.00",
}


def test_requires_sign_in():
    r = TestClient(create_app()).get("/invoices/new", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_happy_path_posts_document():
    c = _client()
    r = c.post("/invoices/new", data=GOOD, follow_redirects=False)
    assert r.status_code == 303 and "/invoices/review/" in r.headers["location"]
    draft = r.headers["location"].rsplit("/", 1)[1]
    r = c.post(f"/invoices/submit/{draft}", follow_redirects=True)
    assert "Document number" in r.text and "AP-26-000118" in r.text


def test_rejects_wrong_total_bad_date_and_duplicate():
    c = _client()
    r = c.post("/invoices/new", data={**GOOD, "invoice_total": "1181.00"})
    assert "E106" in r.text
    r = c.post("/invoices/new", data={**GOOD, "invoice_date": "2026-12-19"})
    assert "E103" in r.text
    dup = {**GOOD, "vendor_id": "V1001", "invoice_number": "inv-bp-4380"}
    r = c.post("/invoices/new", data=dup)
    assert "E201" in r.text and "AP-26-000117" in r.text
