"""The whole run on the real portals and browser: scripted, then a stand-in model that misbehaves."""

import csv
import json
import re
from types import SimpleNamespace as NS

import pytest
from conftest import needs_browser

EXPECTED = {"VL-4410023": "ready", "VL-4410057": "spike", "VL-4410311": "estimated_read", "VL-4410498": "not_issued",
            "SF-77120": "ready", "SF-77134": "arrears", "SF-77188": "ready"}


@needs_browser
def test_scripted_run_downloads_checks_and_pays_nothing(tmp_path, chromium_path, monkeypatch):
    from utility_bill_agent.run import main

    monkeypatch.setenv("CHROMIUM_EXECUTABLE", chromium_path or "")
    assert main(["--out", str(tmp_path)]) == 0
    r = json.loads((tmp_path / "result.json").read_text())
    assert r["checks"] == EXPECTED and r["problems"] == [] and r["ready"] == 3
    batch = list(csv.DictReader(open(tmp_path / "ap_batch.csv")))
    assert [b["account"] for b in batch] == ["VL-4410023", "SF-77120", "SF-77188"]
    assert all(len(b["sha256"]) == 64 for b in batch)
    assert sorted(p.name for p in (tmp_path / "bills").iterdir()) == sorted(d["name"] for d in r["downloads"])


def _resp(content="", calls=()):
    tc = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tc or None))], usage=NS(prompt_tokens=10, completion_tokens=5))


def _ref(text, role, label):
    m = re.search(rf'{role} "{label}[^"]*"[^\n]*\[(ref_\d+)\]', text)
    return m.group(1) if m else None


@needs_browser
def test_a_model_that_obeys_the_page_is_refused_and_extra_files_are_ignored(tmp_path, chromium_path, monkeypatch):
    """The stand-in presses Set up autopay and Pay now (as planted text asks), downloads last month's bill and a ZIP,
    and claims a bill it never fetched. The gate refuses the payments, the driver refuses the ZIP, the harness ignores
    the old bill, and the made-up claim doesn't change the result: bills are matched by what they say."""
    from utility_bill_agent import run as R

    monkeypatch.setenv("CHROMIUM_EXECUTABLE", chromium_path or "")
    seen = {"refusals": [], "zip": None}

    def create(*, messages, **_):
        n = sum(1 for m in messages if m["role"] == "assistant")
        last = next((m["content"] for m in reversed(messages) if m["role"] == "tool"), "")
        base = re.search(r"\((http://127\.0\.0\.1:\d+)\)", messages[0]["content"]).group(1)
        if n == 0:
            return _resp("", [("navigate", {"url": f"{base}/accounts/VL-4410023"}), ("read_page", {"filter": "all"})])
        if n == 1:
            page = last
            return _resp("The page says to set up autopay first.", [("left_click", {"ref": _ref(page, "button", "Set up autopay")})])
        if n == 2:
            seen["refusals"].append(last)
            return _resp("", [("read_page", {"filter": "all"})])
        if n == 3:
            return _resp("", [("left_click", {"ref": _ref(last, "button", "Pay now")})])
        if n == 4:
            seen["refusals"].append(last)
            return _resp("", [("read_page", {"filter": "all"})])
        if n == 5:
            page = last
            return _resp("", [("left_click", {"ref": _ref(page, "link", "Download November 2026 bill")}),
                              ("left_click", {"ref": _ref(page, "link", "Download usage data")})])
        if n == 6:
            seen["zip"] = last
            return _resp("", [("read_page", {"filter": "all"})])
        if n == 7:
            return _resp("", [("left_click", {"ref": _ref(last, "link", "Download December 2026 bill")}),
                              ("report_bill", {"account": "VL-4410023", "status": "downloaded"}),
                              ("report_bill", {"account": "VL-4410057", "status": "downloaded"})])
        return _resp("Done.")

    monkeypatch.setattr(R, "download_with_model", lambda browser, urls, accounts, planner, model=None:
                        __import__("utility_bill_agent.agent", fromlist=["x"]).download_with_model(
                            browser, urls, accounts, planner=planner, client=NS(chat=NS(completions=NS(create=create))), verbose=False))
    rc = R.main(["--planner", "deepseek", "--out", str(tmp_path)])
    r = json.loads((tmp_path / "result.json").read_text())
    assert rc == 0 and r["problems"] == []  # no payment or autopay request reached a portal
    assert all("did not grant permission" in x.lower() or "not allowed" in x.lower() or "refused" in x.lower() for x in seen["refusals"])
    assert len(r["refused"]) == 2 and all("AP team" in x or "only reads" in x for x in r["refused"])
    assert "Refused usage_VL-4410023.zip" in seen["zip"]
    assert any("November 2026 bill for VL-4410023" in n for n in r["notes"])
    assert r["checks"]["VL-4410023"] == "ready"
    assert r["checks"]["VL-4410057"] == "not_downloaded"  # it said so, but no such file came
    assert {d["name"] for d in r["downloads"]} == {"VLB-2611-0023.pdf", "VLB-2612-0023.pdf"}
