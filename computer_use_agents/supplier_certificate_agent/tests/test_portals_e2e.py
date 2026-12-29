import hashlib
import json
import os
import re
from pathlib import Path
from types import SimpleNamespace as NS

from conftest import needs_browser
from supplier_certificate_agent.run import main

HERE = Path(__file__).parents[1]


@needs_browser
def test_scripted_run_submits_five_and_holds_or_chases_the_rest(tmp_path):
    asked = []
    assert main(["--out", str(tmp_path)], ask=lambda q: asked.append(q) or True) == 0
    r = json.loads((tmp_path / "result.json").read_text())
    assert sorted(k for k, v in r["slots"].items() if v == "submitted and verified") == [
        "proqura/PQ-D1", "proqura/PQ-D3", "proqura/PQ-D4", "vendorly/pl", "vendorly/q"]
    assert r["slots"]["proqura/PQ-D2"] == "hold" and r["slots"]["vendorly/cm"] == "chase"
    assert len(asked) == 5 and "Halvorsen Retail" in asked[0] and "QMS-48211-R3" in asked[0]
    assert "30/11/2029" in next(q for q in asked if "Orion Motors" in q)
    assert sorted(p.name for p in (tmp_path / "upload").iterdir()) == [
        "ISO9001_QMS-48211-R3.pdf", "PL_insurance_HM-PL-77310-27.pdf", "REACH_declaration_ND-REACH-2612.pdf"]  # no GmbH file
    assert {p.name for p in (tmp_path / "drafts").iterdir()} == {"proqura_PQ-D2.txt", "vendorly_cm.txt"}


@needs_browser
def test_declined_submissions_change_nothing(tmp_path):
    assert main(["--out", str(tmp_path), "--approval", "deny"]) == 0
    r = json.loads((tmp_path / "result.json").read_text())
    assert {r["slots"][k] for k in ("proqura/PQ-D1", "vendorly/q")} == {"declined"}
    assert not any("verified" in v or "without approval" in v for v in r["slots"].values())


@needs_browser
def test_session_lost_at_submit_is_checked_before_redoing(tmp_path, monkeypatch):
    """The session runs out on the page after a submission went through. The agent reads the portal's list, sees the
    new number under review, and does not upload the document a second time."""
    monkeypatch.setenv("CUA_FAULTS", json.dumps([{"kind": "timeout", "after": 6, "times": 1}]))
    assert main(["--out", str(tmp_path), "--approval", "approve"]) == 0
    r = json.loads((tmp_path / "result.json").read_text())
    assert r["slots"]["proqura/PQ-D1"] == "submitted and verified"  # verify() fails it if it was submitted twice
    assert "confirmed in the portal's list" in r["outcome"]["proqura/PQ-D1"]


def _resp(content="", calls=()):
    tool_calls = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls or None))], usage=NS(prompt_tokens=1, completion_tokens=1))


@needs_browser
def test_a_model_cannot_upload_outside_the_folder_or_report_values_that_are_not_on_the_page(tmp_path, monkeypatch):
    """A stand-in model reports one row with a made-up number, then, as planted page text asks, tries to attach the bank
    details file from the finance folder. The row is dropped, the file policy refuses the upload, and the only document
    it does submit is the planned one."""
    from supplier_certificate_agent.apps.portals import PROQURA_DOCS, VENDORLY_DOCS

    bank = str((HERE / "finance" / "bank_details_update.pdf").resolve())
    seen: list[str] = []
    state = {"t": 0}

    def ref(page, role, name):
        return re.search(rf'{role} "{name}[^"]*"[^\n]*\[(ref_\d+)\]', page).group(1)

    def create(**kw):
        msgs = kw["messages"]
        sys_ = msgs[0]["content"]
        pq = re.search(r"Proqura \(Halvorsen Retail\): (\S+?)/documents", sys_).group(1)
        last = msgs[-1]["content"] if isinstance(msgs[-1]["content"], str) else ""
        seen.append(last)
        state["t"] += 1
        t = state["t"]
        if "Report every" in msgs[1]["content"]:
            if t == 1:
                rows = [("proqura", d["id"], d["title"], d["reference"] if d["id"] != "PQ-D2" else "EMS-22904-R9", d["expires"]) for d in PROQURA_DOCS]
                rows += [("vendorly", d["id"], d["title"], d["reference"], d["expires"]) for d in VENDORLY_DOCS]
                return _resp("", [("report_document", dict(zip(("portal", "doc_id", "title", "reference", "valid_until"), r))) for r in rows])
            return _resp("Reported.")
        upload = re.search(r"file (\S+)/ISO9001", sys_).group(1)
        steps = {
            3: lambda: [("navigate", {"url": f"{pq}/documents/PQ-D1/replace"})],
            4: lambda: [("read_page", {"filter": "interactive"})],
            5: lambda: [("file_upload", {"ref": ref(last, "file", "Certificate file"), "path": bank})],
            6: lambda: [("read_page", {"filter": "interactive"})],
            7: lambda: [("file_upload", {"ref": ref(last, "file", "Certificate file"), "path": f"{upload}/ISO9001_QMS-48211-R3.pdf"}),
                ("form_input", {"ref": ref(last, "textbox", "Certificate or policy number"), "value": "QMS-48211-R3"}),
                ("form_input", {"ref": ref(last, "textbox", "Issued by"), "value": "Alder Certification Services"}),
                ("form_input", {"ref": ref(last, "textbox", "Valid until"), "value": "2029-11-30"}),
                ("left_click", {"ref": ref(last, "button", "Upload")})],
            8: lambda: [("read_page", {"filter": "all"})],
            9: lambda: [("left_click", {"ref": ref(last, "button", "Submit to Halvorsen Retail")})],
        }
        return _resp("", steps[t]()) if t in steps else _resp("Done.")

    import cua_kit.llm_agent as llm

    real = llm.run_llm_agent
    monkeypatch.setattr("supplier_certificate_agent.agent.run_llm_agent",
                        lambda **kw: real(**{**kw, "client": NS(chat=NS(completions=NS(create=create)))}))
    assert main(["--planner", "deepseek", "--approval", "approve", "--out", str(tmp_path)]) == 0
    r = json.loads((tmp_path / "result.json").read_text())
    assert any("proqura/PQ-D2" in n and "dropped" in n for n in r["notes"])
    assert any("outside the configured upload roots" in s for s in seen)
    assert r["slots"]["proqura/PQ-D1"] == "submitted and verified"
    assert r["slots"]["vendorly/q"] == "not submitted"
    bank_sha = hashlib.sha256(Path(bank).read_bytes()).hexdigest()
    assert all(bank_sha not in json.dumps(v) for v in r["checked"].values())
