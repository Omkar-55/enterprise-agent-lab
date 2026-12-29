from datetime import date

from supplier_certificate_agent.docs import HERE, Row, decide, load_register, read_folder, reminder


REG = load_register()
DOCS = read_folder(HERE / "certificates", REG)
TODAY = date(2026, 12, 29)


def _one(row: Row, docs=DOCS):
    return decide([row], docs, REG, TODAY)[0]


def test_certificates_are_read_from_the_pdfs():
    by = {d.kind: d for d in DOCS}
    assert by["iso9001"].reference == "QMS-48211-R3" and by["iso9001"].valid_until == "2029-11-30"
    assert by["product_liability"].issuer == "Harbor Mutual General Insurance"
    assert by["iso14001"].organisation == "Northfield Components GmbH"


def test_replace_uses_the_portals_own_date_format():
    a = _one(Row("vendorly", "q", "Quality certification (ISO 9001)", "QMS-48211-R2", "31/12/2026"))
    assert a.decision == "replace" and a.values["valid_until"] == "30/11/2029" and a.file == "ISO9001_QMS-48211-R3.pdf"
    a = _one(Row("proqura", "PQ-D1", "ISO 9001 certificate", "QMS-48211-R2", "2026-12-31"))
    assert a.values["valid_until"] == "2029-11-30"


def test_a_renewal_for_another_legal_entity_is_held_not_uploaded():
    a = _one(Row("proqura", "PQ-D2", "ISO 14001 certificate", "EMS-22904-R1", "2027-01-20"))
    assert a.decision == "hold" and "GmbH" in a.why
    assert "held back" in reminder(a, REG, "Halvorsen Retail")


def test_missing_renewal_is_chased_and_valid_documents_are_left():
    assert _one(Row("vendorly", "cm", "Conflict minerals reporting template (CMRT)", "CMRT-2025-NF", "15/01/2027")).decision == "chase"
    assert _one(Row("proqura", "PQ-D1", "ISO 9001 certificate", "QMS-48211-R2", "2027-06-30")).decision == "leave"
    assert _one(Row("vendorly", "bc", "Business continuity plan", "BCP-NF-2026", "30/06/2027")).decision == "leave"


def test_a_file_that_is_not_newer_is_not_uploaded():
    a = _one(Row("proqura", "PQ-D3", "Product liability insurance", "HM-PL-77310-27", "2027-12-31"), DOCS)
    assert a.decision == "leave"  # already current: outside the window
    a = decide([Row("proqura", "PQ-D3", "Product liability insurance", "HM-PL-77310-27", "2027-12-31")], DOCS, REG, date(2027, 12, 1))[0]
    assert a.decision == "chase" and "not newer" in a.why


def test_an_unreadable_portal_date_is_held():
    assert _one(Row("proqura", "PQ-D1", "ISO 9001 certificate", "QMS-48211-R2", "end of year")).decision == "hold"
