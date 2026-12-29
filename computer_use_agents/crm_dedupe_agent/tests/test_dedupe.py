from crm_dedupe_agent.apps.data import fresh
from crm_dedupe_agent.dedupe import make_plan, norm_name, same_company


def test_name_normalisation():
    assert norm_name("ACME Engineering Private Limited") == norm_name("Acme Engineering Pvt Ltd") == "acmeengineering"
    assert norm_name("Blue Wave Logistics LLP") == norm_name("Bluewave Logistics")


def test_planned_merges_and_survivors():
    plan = make_plan(fresh())
    assert [(m.master, m.other) for m in plan.merges] == [("ACC-1002", "ACC-1009"), ("ACC-1004", "ACC-1011"), ("ACC-1007", "ACC-1013")]
    m2 = plan.merges[1]
    assert m2.choices["phone"] == "other" and m2.result["phone"] == "044 4300 1199"  # the duplicate was updated more recently
    assert m2.choices["gstin"] == "master" and m2.result["gstin"] == "33AAFFB2210K1Z1"  # never blank out a value
    assert plan.merges[2].owner_conflict and not plan.merges[0].owner_conflict


def test_different_gstins_are_never_merged():
    plan = make_plan(fresh())
    merged = {m.other for m in plan.merges} | {m.master for m in plan.merges}
    assert "ACC-1012" not in merged and "ACC-1014" not in merged
    pairs = {(r.a, r.b) for r in plan.review}
    assert ("ACC-1006", "ACC-1012") in pairs and ("ACC-1007", "ACC-1014") in pairs
    a, b = fresh()[5], fresh()[11]
    assert same_company(a, b) == (False, "different GSTINs")


def test_empty_master_field_takes_the_duplicates_value():
    accts = fresh()
    accts[1]["phone"] = ""
    accts[8]["phone"] = "020 2765 4499"
    m1 = make_plan(accts).merges[0]
    assert m1.choices["phone"] == "other" and m1.result["phone"] == "020 2765 4499"
