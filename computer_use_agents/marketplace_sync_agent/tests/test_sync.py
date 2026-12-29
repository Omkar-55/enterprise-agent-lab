from marketplace_sync_agent.apps.portals import BAZAARLY, KARTIO
from marketplace_sync_agent.sync import Listing, load_erp, matches, plan

ERP = load_erp()
LISTINGS = [Listing("bazaarly", s, t, p, str(q)) for s, t, p, q in BAZAARLY] + [Listing("kartio", s, t, str(p), str(q), st) for s, t, p, q, st in KARTIO]


def _by(changes):
    return {(c.portal, c.sku): c for c in changes}


def test_routine_changes_go_through_and_big_ones_need_approval():
    c = _by(plan(LISTINGS, ERP)[0])
    assert c[("bazaarly", "HH-KT-101")].decision == "update" and not c[("bazaarly", "HH-KT-101")].needs_approval
    assert c[("bazaarly", "HH-KT-101")].target == {"price": "1249.00", "stock": "140"}
    assert c[("kartio", "HH-SP-822")].needs_approval and "-27%" in c[("kartio", "HH-SP-822")].why


def test_a_price_below_the_floor_is_held_as_a_data_error():
    c = _by(plan(LISTINGS, ERP)[0])
    assert c[("bazaarly", "HH-BL-412")].decision == "hold" and c[("kartio", "HH-BL-412")].decision == "hold"
    assert "below the floor" in c[("kartio", "HH-BL-412")].why


def test_discontinued_products_come_off_sale_with_approval():
    c = _by(plan(LISTINGS, ERP)[0])
    assert c[("bazaarly", "HH-GL-618")].target["stock"] == "0" and c[("bazaarly", "HH-GL-618")].needs_approval
    assert c[("kartio", "HH-GL-618")].decision == "in sync"  # already Inactive with no stock


def test_unknown_listings_are_flagged_and_unlisted_products_are_noted():
    changes, notes = plan(LISTINGS, ERP)
    assert _by(changes)[("bazaarly", "HH-OLD-099")].decision == "flag"
    assert any("HH-CB-720" in n and "bazaarly" in n for n in notes)


def test_prices_compare_across_formats():
    assert matches("bazaarly", {"price": "1,249", "stock": "140"}, {"price": "1249.00", "stock": "140"})
    assert not matches("kartio", {"price": "1249", "stock": "140", "status": "Active"}, {"price": "1249", "stock": "140", "status": "Inactive"})
