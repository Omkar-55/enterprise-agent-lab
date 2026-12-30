from vendor_screening_agent.rules import decide, norm, similar

V = {"vendor_id": "V-1", "name": "Northwind Components Pvt Ltd", "reg_no": "R1", "gstin": "G1", "country": "India"}
CO = {"name": "Northwind Components Private Limited", "reg_no": "R1", "status": "Active", "directors": ["A B"]}
GST = {"legal": "NORTHWIND COMPONENTS PRIVATE LIMITED", "status": "Active", "last_return": "November 2026"}


def test_legal_forms_are_spelled_many_ways():
    assert norm("Northwind Components Pvt. Ltd.") == norm("NORTHWIND COMPONENTS PRIVATE LIMITED")
    assert similar("Orion Freight Forwarders Pvt Ltd", "Orion Freight Forwarding FZE") > 0.85
    assert similar("Sapphire Textiles Pvt Ltd", "Sapphire Trading Co") < 0.85


def test_clear_only_when_all_three_agree():
    assert decide(V, CO, GST, {V["name"]: [], "A B": []}).decision == "clear"
    assert decide(V, dict(CO, status="Struck off"), GST, {}).decision == "reject"
    assert decide(V, CO, dict(GST, status="Cancelled"), {}).decision == "hold"
    assert decide(V, CO, dict(GST, last_return="May 2026"), {}).decision == "review"
    assert decide(V, None, GST, {}).decision == "review"
    assert decide(V, CO, None, {}).decision == "review"


def test_watchlist_hits_by_closeness_and_country():
    hit = lambda name, country: [{"id": "W", "name": name, "country": country, "list": "list"}]  # noqa: E731
    assert decide(V, CO, GST, {V["name"]: hit("Northwind Components Ltd", "India")}).decision == "reject"
    assert decide(V, CO, GST, {V["name"]: hit("Northwind Components FZE", "Iran")}).decision == "review"
    d = decide(V, CO, GST, {V["name"]: hit("Northwind Shipping", "India")})
    assert d.decision == "clear" and "dismissed" in d.notes[0]
    assert decide(V, CO, GST, {"A B": hit("A B", "India")}).decision == "review"  # a director: a person confirms
