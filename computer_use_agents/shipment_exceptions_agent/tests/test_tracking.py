from datetime import datetime
from pathlib import Path

from shipment_exceptions_agent.tracking import classify, ground, load_orders

ORDERS = load_orders(Path(__file__).parents[1] / "orders.csv")
AS_OF = datetime(2026, 12, 29, 12, 0)


def rec(awb, **kw):
    return {"awb": awb, "url": "u", "status": "In transit", "last_event": "", "last_event_time": "29 Dec 2026 08:00",
            "last_location": "", "eta": "", "delivered_on": "", **kw}


def kinds(records):
    return {(f.order_id, f.kind) for f in classify(ORDERS, records, AS_OF).findings}


def test_delivery_against_promise_and_tier():
    k = kinds({"SW1001": rec("SW1001", status="Delivered", delivered_on="27 Dec 2026"),
               "CC77001": rec("CC77001", status="Delivered", delivered_on="28 Dec 2026")})
    assert ("ORD-501", "on_time") in k and ("ORD-505", "delivered_late") in k
    late = next(f for f in classify(ORDERS, {"CC77001": rec("CC77001", status="Delivered", delivered_on="28 Dec 2026")}, AS_OF).findings
                if f.order_id == "ORD-505")
    assert late.who == "us"  # Gold tier: credit check


def test_exceptions_by_who_acts():
    res = classify(ORDERS, {
        "SW1003": rec("SW1003", status="Exception", last_event="Delivery exception: address incomplete, building number missing"),
        "CC77002": rec("CC77002", status="Held", last_event="Held at customs: commercial invoice copy required"),
        "CC77004": rec("CC77004", status="No information found"),
        "SW1002": rec("SW1002", eta="02 Jan 2027"),
    }, AS_OF)
    who = {(f.order_id, f.kind): f.who for f in res.findings}
    assert who[("ORD-503", "address_issue")] == "customer" and who[("ORD-506", "customs_hold")] == "us"
    assert who[("ORD-508", "not_picked_up")] == "carrier" and who[("ORD-502", "at_risk")] == "customer"


def test_stale_scan_and_due_today():
    k = kinds({"SW1004": rec("SW1004", eta="29 Dec 2026", last_event_time="25 Dec 2026 18:40")})
    assert {("ORD-504", "stale"), ("ORD-504", "at_risk")} <= k


def test_unverified_status_is_not_checked():
    assert ("ORD-507", "not_checked") in kinds({})


def test_ground_against_page_text():
    raw = "<p>Waybill SW1002</p><p>In transit</p><p>Expected delivery: 02 Jan 2027</p><div>28 Dec 2026 23:10</div>"
    good = rec("SW1002", eta="02 Jan 2027", last_event_time="28 Dec 2026 23:10")
    assert ground(good, raw) == []
    assert ground({**good, "eta": "30 Dec 2026"}, raw) == ["eta '30 Dec 2026' is not on the page"]
