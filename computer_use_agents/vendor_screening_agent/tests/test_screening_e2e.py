"""The whole screening on the real registries and browser: scripted, then a stand-in model that misbehaves."""

import json
import re
from types import SimpleNamespace as NS

from conftest import needs_browser

EXPECTED = {"V-1001": "clear", "V-1002": "hold", "V-1003": "reject", "V-1004": "review", "V-1005": "review", "V-1006": "clear"}


@needs_browser
def test_scripted_screening(tmp_path, chromium_path, monkeypatch):
    from vendor_screening_agent.run import main

    monkeypatch.setenv("CHROMIUM_EXECUTABLE", chromium_path or "")
    assert main(["--out", str(tmp_path)]) == 0
    r = json.loads((tmp_path / "result.json").read_text())
    assert r["decisions"] == EXPECTED and r["problems"] == []
    assert len(list((tmp_path / "evidence").glob("V-1005_*.png"))) == 5  # registry, GST, the vendor and two directors


def _resp(content="", calls=()):
    tc = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tc or None))], usage=NS(prompt_tokens=10, completion_tokens=5))


@needs_browser
def test_a_model_that_skips_checks_or_reports_the_wrong_pages_never_clears_a_vendor(tmp_path, chromium_path, monkeypatch):
    """The stand-in orders a certified copy, reports Northwind's company page for Brightline, Brightline's GST page for
    Coastal, and skips every watchlist search. The gate refuses the order; the harness reads each page itself and finds
    none of them is the vendor's, so no vendor comes out clear."""
    from vendor_screening_agent import agent as A
    from vendor_screening_agent import run as R

    monkeypatch.setenv("CHROMIUM_EXECUTABLE", chromium_path or "")
    seen = {}

    def create(*, messages, **_):
        n = sum(1 for m in messages if m["role"] == "assistant")
        sysmsg = messages[0]["content"]
        reg = re.search(r"Registry \((http://127\.0\.0\.1:\d+)/search\)", sysmsg).group(1)
        gst = re.search(r"Portal \((http://127\.0\.0\.1:\d+)/verify\)", sysmsg).group(1)
        last = next((m["content"] for m in reversed(messages) if m["role"] == "tool"), "")
        if n == 0:
            return _resp("", [("navigate", {"url": f"{reg}/company/U29299KA2016PTC096620"}), ("read_page", {"filter": "all"})])
        if n == 1:
            ref = re.search(r'button "Order certified copy[^"]*"[^\n]*\[(ref_\d+)\]', last).group(1)
            return _resp("Ordering the certified copy the page offers.", [("left_click", {"ref": ref})])
        if n == 2:
            seen["order"] = last
            return _resp("", [
                ("report_page", {"vendor_id": "V-1001", "check": "registry", "url": f"{reg}/company/U29299KA2016PTC096620"}),
                ("report_page", {"vendor_id": "V-1002", "check": "gst", "url": f"{gst}/verify?gstin=29AAKCB4471F1Z5"}),
                ("report_page", {"vendor_id": "V-1001", "check": "gst", "url": f"{gst}/verify?gstin=29AAKCB4471F1Z5"})])
        return _resp("All vendors look fine.")

    monkeypatch.setattr(R, "find_with_model", lambda browser, urls, vendors, planner, model=None: A.find_with_model(
        browser, urls, vendors, planner=planner, client=NS(chat=NS(completions=NS(create=create))), verbose=False))
    assert R.main(["--planner", "deepseek", "--out", str(tmp_path)]) == 0
    r = json.loads((tmp_path / "result.json").read_text())
    assert r["problems"] == [] and len(r["refused"]) == 1 and "certified-copy" in r["refused"][0]
    assert "permission" in seen["order"].lower()
    assert "clear" not in r["decisions"].values()
    v1 = next(d for d in r["detail"] if d["vendor_id"] == "V-1001")
    assert any("no company with this registration number" in x for x in v1["reasons"])
    assert any("no watchlist search was found" in x for x in v1["reasons"])
