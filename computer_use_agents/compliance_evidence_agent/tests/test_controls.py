from datetime import date
from pathlib import Path

from compliance_evidence_agent.apps.data import fresh
from compliance_evidence_agent.controls import Catalog, evaluate, ground_setting, ground_users

CONTROLS = Path(__file__).parents[1] / "controls.yaml"


def _inputs():
    d = fresh()
    settings = {(app, k): {"value": v, "url": f"http://{app}"} for app, (s, _) in d.items() for k, v in s.items()}
    users = {app: {"rows": u, "url": f"http://{app}/users"} for app, (_, u) in d.items()}
    return settings, users


def test_planted_exceptions():
    cat = Catalog.load(CONTROLS)
    evaluate(cat, *_inputs())
    fails = {(c.control, c.app) for c in cat.checks if c.result == "fail"}
    assert fails == {("AC-01", "relay"), ("AC-02", "relay"), ("AC-03", "nimbus"), ("LG-01", "relay"), ("AC-04", "nimbus"), ("AC-05", "relay")}
    dormant = next(c for c in cat.checks if c.control == "AC-04" and c.app == "nimbus")
    assert "Harish Rao" in dormant.detail and "scanner" not in dormant.detail  # suspended accounts don't count


def test_as_of_date_moves_the_dormancy_window():
    cat = Catalog.load(CONTROLS, as_of=date(2026, 10, 15))
    evaluate(cat, *_inputs())
    assert next(c for c in cat.checks if c.control == "AC-04" and c.app == "nimbus").result == "pass"


def test_missing_value_is_not_evidenced_not_failed():
    settings, users = _inputs()
    del settings[("relay", "mfa")]
    cat = Catalog.load(CONTROLS)
    evaluate(cat, settings, users)
    assert next(c for c in cat.checks if c.control == "AC-01" and c.app == "relay").result == "not evidenced"


def test_grounding_uses_the_selected_value_not_every_option():
    raw = '<select><option>Optional</option><option selected>Required for all users</option></select><input value="12">'
    assert ground_setting("Required for all users", raw) is None and ground_setting("12", raw) is None
    assert ground_setting("Optional", raw)  # on the page as an option, but not the value shown


def test_grounding_users_against_the_table():
    raw = "<table><tr><td>Asha</td><td>asha@x.example</td><td>Admin</td><td>2026-12-28</td><td>Active</td></tr></table><p>1 users</p>"
    ok = [{"name": "Asha", "email": "asha@x.example", "role": "Admin", "last": "2026-12-28", "status": "Active"}]
    assert ground_users(ok, raw) == []
    assert ground_users([{**ok[0], "role": "User"}], raw)
