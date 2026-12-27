from fastapi.testclient import TestClient

from qa_regression_agent.apps.shop import create_app


def _estimate(release, qty):
    c = TestClient(create_app(release))
    return c.post("/orders/HR-100245/return", data={"sku": "KB-750", "quantity": str(qty), "reason": "Damaged"}).text


def test_current_build_is_correct():
    assert "₹1,798.00" in _estimate("2.4.0", 2)
    assert "return more than you ordered (2)" in _estimate("2.4.0", 3)
    c = TestClient(create_app("2.4.0"))
    assert "Address saved" in c.post("/orders/HR-100245/address", data={"line1": "x", "city": "Bengaluru", "pincode": "560102"}).text
    assert "/track/BLR778812345" in c.get("/orders/lookup", params={"order_id": "HR-100245", "email": "asha.k@example.com"}).text


def test_release_candidate_has_the_seeded_regressions():
    assert "₹899.00" in _estimate("2.4.1-rc", 2)
    assert "Estimated refund" in _estimate("2.4.1-rc", 3)
    c = TestClient(create_app("2.4.1-rc"))
    assert "Invalid pincode" in c.post("/orders/HR-100245/address", data={"line1": "x", "city": "Bengaluru", "pincode": "560102"}).text
    assert c.get("/track/undefined").status_code == 404
