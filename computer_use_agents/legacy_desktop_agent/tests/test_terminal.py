from legacy_desktop_agent.agent import normalise
from legacy_desktop_agent.terminal.kestrel400 import CELL_H, CELL_W, Kestrel400


def _claim_screen(policy="MTR4418820"):
    k = Kestrel400()
    k.type_text("3")
    k.key("Return")
    k.type_text(policy)
    k.key("Return")
    return k


def test_menu_and_policy_lookup():
    k = _claim_screen()
    assert k.screen.id == "CLM020" and "ANAND RAO" in k.screen_text()
    k2 = _claim_screen("XYZ0000000")
    assert k2.screen.id == "CLM010" and "E-102" in k2.message


def test_numeric_fields_and_auto_skip():
    k = _claim_screen()
    k.type_text("AB")
    assert "DIGITS ONLY" in k.message
    k.message = ""
    k.type_text("22122026")  # fills the 8-character field, cursor jumps to time
    assert k._field_at_cursor().name == "loss_time"


def test_click_moves_cursor_into_a_field():
    k = _claim_screen()
    k.click(31 * CELL_W + 3, 19 * CELL_H + 5)  # inside the amount field
    assert k._field_at_cursor().name == "amount"


def _fill(k, amount):
    for text in ("22122026", "1830", "AC"):
        k.type_text(text)
    for text in ("BENGALURU", "REAR ENDED", "", amount):
        if text:
            k.type_text(text)
        k.key("Tab")
    k.key("F10")


def test_business_rules():
    k = _claim_screen()
    _fill(k, "700000")
    assert k.message.startswith("E-340") and not k.claims
    lapsed = _claim_screen("HOM2290147")
    for text in ("10122026", "2300", "FL"):
        lapsed.type_text(text)
    lapsed.type_text("KOCHI")
    lapsed.key("Tab")
    lapsed.type_text("LEAK")
    lapsed.key("Tab")
    lapsed.key("Tab")
    lapsed.type_text("62500")
    lapsed.key("F10")
    assert lapsed.message.startswith("E-417") and not lapsed.claims


def test_registration():
    k = _claim_screen()
    _fill(k, "85000")
    assert k.screen.id == "DONE" and k.claims[0]["amount"] == 85000 and k.claims[0]["claim_no"] == "CL26-0004471"


def test_normalise_handles_indian_amounts_and_causes():
    v = normalise({"policy_number": "MTR-4419054", "date_of_loss": "2026-12-24", "time_of_loss": "06:45",
                   "what_happened": "Car stolen from the parking", "where": "Hyderabad", "estimated_loss": "₹4,20,000"})
    assert (v["policy"], v["loss_date"], v["loss_time"], v["cause"], v["amount"]) == ("MTR4419054", "24122026", "0645", "TH", "420000")
