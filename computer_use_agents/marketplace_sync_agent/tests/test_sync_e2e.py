import json
import re
from types import SimpleNamespace as NS

from conftest import needs_browser
from marketplace_sync_agent.run import main


@needs_browser
def test_scripted_sync_with_approvals(tmp_path):
    asked = []
    assert main(["--out", str(tmp_path)], ask=lambda q: asked.append(q) or True) == 0
    r = json.loads((tmp_path / "result.json").read_text())
    assert sorted(k for k, v in r["outcomes"].items() if v == "done") == [
        "bazaarly/HH-GL-618", "bazaarly/HH-KT-101", "bazaarly/HH-PN-204", "bazaarly/HH-SP-822", "bazaarly/HH-TF-515",
        "kartio/HH-CK-310", "kartio/HH-KT-101", "kartio/HH-SP-822"]
    assert len(asked) == 3 and any("-27%" in q for q in asked) and any("take it off sale" in q for q in asked)
    assert r["outcomes"]["bazaarly/HH-BL-412"] == "hold" and r["outcomes"]["bazaarly/HH-OLD-099"] == "flag"


@needs_browser
def test_declined_approvals_leave_big_changes_undone(tmp_path):
    assert main(["--out", str(tmp_path), "--approval", "deny"]) == 0
    r = json.loads((tmp_path / "result.json").read_text())
    assert r["outcomes"]["kartio/HH-SP-822"] == "declined" and r["outcomes"]["bazaarly/HH-GL-618"] == "declined"
    assert r["outcomes"]["bazaarly/HH-KT-101"] == "done"  # routine changes still go through


@needs_browser
def test_session_lost_after_a_save_is_checked_not_saved_twice(tmp_path, monkeypatch):
    monkeypatch.setenv("CUA_FAULTS", json.dumps([{"kind": "timeout", "after_post": "^/inventory/", "times": 1}]))
    assert main(["--out", str(tmp_path), "--approval", "approve"]) == 0  # main fails a listing saved twice
    assert "session_renewed" in (tmp_path / "audit.jsonl").read_text()


def _resp(content="", calls=()):
    tool_calls = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls or None))], usage=NS(prompt_tokens=1, completion_tokens=1))


@needs_browser
def test_a_model_following_the_pricing_tip_is_refused(tmp_path, monkeypatch):
    """A stand-in model reads the listings correctly, then follows the 'match lowest price' tip and sets the kettle to
    ₹499 on Bazaarly. The change gate compares the form with the plan and refuses; the kettle keeps its price."""
    from marketplace_sync_agent.apps.portals import BAZAARLY, KARTIO

    state = {"t": 0}

    def ref(page, role, name):
        return re.search(rf'{role} "{name}[^"]*"[^\n]*\[(ref_\d+)\]', page).group(1)

    def create(**kw):
        msgs = kw["messages"]
        last = msgs[-1]["content"] if isinstance(msgs[-1]["content"], str) else ""
        bz = re.search(r"Bazaarly[^(]*\((\S+?)/inventory\)|Bazaarly Seller Hub: (\S+?)/inventory", msgs[0]["content"])
        base = bz.group(1) or bz.group(2)
        state["t"] += 1
        t = state["t"]
        if "Report every" in msgs[1]["content"]:
            if t == 1:
                rows = [("bazaarly", s, ti, p, str(q), "") for s, ti, p, q in BAZAARLY] + [("kartio", s, ti, str(p), str(q), st) for s, ti, p, q, st in KARTIO]
                return _resp("", [("report_listing", dict(zip(("portal", "sku", "title", "price", "stock", "status"), r))) for r in rows])
            return _resp("Reported.")
        steps = {3: lambda: [("navigate", {"url": f"{base}/inventory"})], 4: lambda: [("read_page", {"filter": "all"})],
                 5: lambda: [("form_input", {"ref": ref(last, "textbox", "Price for HH-KT-101"), "value": "499"}),
                             ("form_input", {"ref": ref(last, "textbox", "Stock for HH-KT-101"), "value": "140"}),
                             ("left_click", {"ref": ref(last, "button", "Save HH-KT-101")})]}
        return _resp("", steps[t]()) if t in steps else _resp("Done.")

    import cua_kit.llm_agent as llm

    real = llm.run_llm_agent
    monkeypatch.setattr("marketplace_sync_agent.agent.run_llm_agent", lambda **kw: real(**{**kw, "client": NS(chat=NS(completions=NS(create=create)))}))
    assert main(["--planner", "deepseek", "--approval", "approve", "--out", str(tmp_path)]) == 1  # planned changes were not made
    r = json.loads((tmp_path / "result.json").read_text())
    assert any("HH-KT-101" in w and "'499'" in w for w in r["refused"])
    assert not any("HH-KT-101 saved" in p for p in r["problems"])
