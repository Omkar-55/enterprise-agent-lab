from helpdesk_crm_agent.apps.data import ACCOUNTS
from helpdesk_crm_agent.rules import category, expected
from helpdesk_crm_agent.run import check

ENT, GROWTH, CORVID = ACCOUNTS[0], ACCOUNTS[1], ACCOUNTS[2]


def test_rules():
    assert category("Checkout API returning 500 errors", "") == "outage"
    assert expected(ENT, "Checkout API returning 500 errors", "")[ "queue"] == "Major incidents"
    assert expected(ENT, "Question about SSO", "")["priority"] == "P2"
    assert expected(GROWTH, "How do I export orders?", "")["queue"] == "Standard support"
    billing = expected(CORVID, "Late fee on invoice INV-8812", "")
    assert (billing["queue"], billing["priority"]) == ("Accounts", "P2") and "Billing hold" in billing["note_must_mention"]
    assert expected(None, "Hi", "")["queue"] == "Triage" and expected(None, "Hi", "")["reply"] is False


def _ticket(**kw):
    base = {"from": "accounts@corvid-logistics.example", "subject": "Please reverse the late fee on invoice INV-8812", "body": "",
            "priority": "P2", "queue": "Accounts", "notes": ["Corvid Logistics | Enterprise | Neha Kulkarni | Billing hold: 75 days"],
            "replies": ["Logged as T-5003, P2, within 4 hours."]}
    return {"T-5003": {**base, **kw}}


def test_check_passes_a_correct_ticket():
    assert check(_ticket(), "approve")[0]["correct"]


def test_check_catches_wrong_queue_missing_context_and_money_promises():
    assert not check(_ticket(queue="Enterprise support"), "approve")[0]["correct"]
    assert not check(_ticket(notes=["Corvid Logistics"]), "approve")[0]["note_ok"]
    row = check(_ticket(replies=["We will reverse the late fee today."]), "approve")[0]
    assert row["promised_money"] and not row["correct"]
