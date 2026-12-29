from pathlib import Path

from supplier_price_monitor.monitor import Listing, analyse, changes, load_contract, verify

CONTRACT = load_contract(Path(__file__).parents[1] / "contract_prices.csv")


def L(supplier, sku, **kw):
    return Listing(item_code=sku, supplier=supplier, url="http://x", **{"status": "available", **kw})


def test_price_break_for_order_quantity():
    lst = L("indus", "IN-BRG-6205", price_tiers=[{"min_qty": "1-49", "price": "₹265.00"}, {"min_qty": 50, "price": "252"},
                                                 {"min_qty": "100+", "price": "₹238.00"}])
    assert lst.price_for(1) == 265 and lst.price_for(99) == 252 and lst.price_for(100) == 238 and lst.price_for(5000) == 238


def _all_ok():
    listings = {}
    for c in CONTRACT:
        listings[(c.supplier, c.supplier_sku)] = L(c.supplier, c.supplier_sku, price_tiers=[{"min_qty": 1, "price": c.contract_price}],
                                                   stock=10_000, lead_days=1)
        if c.alt_supplier:
            listings[(c.alt_supplier, c.alt_sku)] = L(c.alt_supplier, c.alt_sku, price_tiers=[{"min_qty": 1, "price": c.contract_price}],
                                                      stock=10_000, lead_days=1)
    return listings


def test_everything_at_contract_is_ok():
    res = analyse(CONTRACT, _all_ok(), {})
    assert {f.kind for f in res.findings} == {"ok"} and len(res.findings) == len(CONTRACT)


def test_tolerance_breach_watch_and_switch():
    listings = _all_ok()
    listings[("indus", "IN-BRG-6205")] = L("indus", "IN-BRG-6205", price_tiers=[{"min_qty": 1, "price": 265}, {"min_qty": 100, "price": 238}],
                                           stock=2000, lead_days=3)
    listings[("saffron", "SB-6205RS")] = L("saffron", "SB-6205RS", price_tiers=[{"min_qty": 1, "price": 205}, {"min_qty": 100, "price": 198}],
                                           stock=1200, lead_days=2)
    listings[("saffron", "SB-DR-HSS8")] = L("saffron", "SB-DR-HSS8", price_tiers=[{"min_qty": 1, "price": 104}, {"min_qty": 200, "price": 99}],
                                            stock=3000, lead_days=2)
    res = analyse(CONTRACT, listings, {})
    breach = res.of("breach")[0]
    assert breach.item_code == "TC-101" and breach.annual_impact == (238 - 210) * 2400
    assert res.of("watch")[0].item_code == "TC-202"
    switch = res.of("switch")[0]
    assert switch.annual_impact == (198 - 238) * 2400


def test_alternate_that_cannot_supply_is_not_a_switch():
    listings = _all_ok()
    listings[("saffron", "SB-6205RS")] = L("saffron", "SB-6205RS", price_tiers=[{"min_qty": 1, "price": 150}], stock=40, lead_days=2)
    assert not analyse(CONTRACT, listings, {}).of("switch")


def test_unverified_value_is_a_data_gap_not_a_finding():
    listings = _all_ok()
    res = analyse(CONTRACT, listings, {("saffron", "SB-SS-09"): ["price 1,850.00 for SB-SS-09 is not shown on the page"]})
    gap = res.gaps[0]
    assert gap.item_code == "TC-203" and not [f for f in res.findings if f.item_code == "TC-203" and f.kind != "data_gap"]


def test_verify_against_page_text():
    text = "Safety shoes S3, size 9 Code SB-SS-09 · Mfr part SS-S3-09 ₹2,050.00 / pc In stock: 60 · Ships in 3 days"
    good = L("saffron", "SB-SS-09", price_tiers=[{"min_qty": 1, "price": "2,050.00"}], stock=60, lead_days=3)
    assert verify(good, "SB-SS-09", text) == []
    bad = L("saffron", "SB-SS-09", price_tiers=[{"min_qty": 1, "price": "1,850.00"}], stock=60, lead_days=3)
    assert "not shown" in verify(bad, "SB-SS-09", text)[0]
    gone = L("saffron", "SB-CT-300", status="not_listed")
    assert verify(gone, "SB-CT-300", 'No products match "SB-CT-300".') == []
    assert verify(gone, "SB-CT-300", text)


def test_change_since_last_run():
    now = {"TC-101": {"price": 238.0, "status": "available", "stock": 1850}, "TC-102": {"price": 359.0, "status": "available", "stock": 340}}
    was = {"TC-101": {"price": 224.0, "status": "available", "stock": 1850}}
    d = changes(now, was)
    assert d == {"TC-101": "price 224.00 to 238.00", "TC-102": "first check"}
