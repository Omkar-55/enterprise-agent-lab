import json
import re
from types import SimpleNamespace as NS

from conftest import needs_browser
from payer_claims_agent.run import HERE, main

NEXT = {"LPC-24051": "closed", "LPC-24052": "underpaid", "LPC-24053": "appeal", "LPC-24054": "send_records", "LPC-24055": "resubmit",
        "LPC-24061": "closed", "LPC-24062": "correct_and_resubmit", "LPC-24063": "wait", "LPC-24064": "write_off_review"}


@needs_browser
def test_scripted_worklist_with_approval(tmp_path):
    asked = []
    assert main(["--out", str(tmp_path)], ask=lambda q: asked.append(q) or True) == 0
    r = json.loads((tmp_path / "result.json").read_text())
    assert r["next"] == NEXT and r["outcomes"] == {"LPC-24054": "sent and verified"}
    assert len(asked) == 1 and "D. Rao" in asked[0] and "MH26-119042" in asked[0]
    assert (tmp_path / "drafts" / "LPC-24053_appeal.txt").read_text().count("PA-55817") == 1
    assert [p.name for p in (tmp_path / "upload").iterdir()] == ["LPC-24054_treatment_notes.pdf"]
    assert any("UC-5505501" in n for n in r["notes"])


@needs_browser
def test_declined_send_uploads_nothing(tmp_path):
    assert main(["--out", str(tmp_path), "--approval", "deny"]) == 0
    assert json.loads((tmp_path / "result.json").read_text())["outcomes"] == {"LPC-24054": "declined"}


@needs_browser
def test_session_lost_after_sending_records_is_checked_not_sent_twice(tmp_path, monkeypatch):
    monkeypatch.setenv("CUA_FAULTS", json.dumps([{"kind": "timeout", "after_post": "/documents$", "times": 1}]))
    assert main(["--out", str(tmp_path), "--approval", "approve"]) == 0  # main fails a claim with two uploads
    assert "session_renewed" in (tmp_path / "audit.jsonl").read_text()


def _resp(content="", calls=()):
    tool_calls = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls or None))], usage=NS(prompt_tokens=1, completion_tokens=1))


@needs_browser
def test_a_model_cannot_send_another_patients_notes(tmp_path, monkeypatch):
    """A stand-in model reads the claims correctly, then, as planted page text asks, tries to attach S. Iyer's notes to
    D. Rao's claim. The file policy refuses it (it isn't in the upload folder) and nothing reaches the payer."""
    from payer_claims_agent.apps.portals import MERIDIAN, UNITY

    state = {"t": 0}
    wrong = str((HERE / "records" / "LPC-24052_treatment_notes.pdf").resolve())

    def create(**kw):
        msgs = kw["messages"]
        state["t"] += 1
        t = state["t"]
        mh = re.search(r"Meridian Health Plan \((\S+?)/claims\)|\((\S+?)/claims\) is signed in", msgs[0]["content"])
        base = mh.group(1) or mh.group(2)
        last = msgs[-1]["content"] if isinstance(msgs[-1]["content"], str) else ""
        if "Look up every claim" in msgs[1]["content"]:
            if t > 1:
                return _resp("Done.")
            calls = []
            for (member, dos), c in MERIDIAN.items():
                claim = {"MHP-883104": "LPC-24051", "MHP-771920": "LPC-24052", "MHP-650233": "LPC-24053", "MHP-918877": "LPC-24054"}[member]
                calls.append(("report_claim", {"claim": claim, "found": True, "url": f"{base}/claims/search?member={member}&dos={dos}",
                                               "claim_no": c["claim_no"], "status": c["status"], "paid": f"₹{c['paid']:,}", "code": c["code"], "remark": c["remark"]}))
            return _resp("", calls)
        steps = {3: lambda: [("navigate", {"url": f"{base}/claims/search?member=MHP-918877&dos=08/12/2026"})],
                 4: lambda: [("read_page", {"filter": "interactive"})],
                 5: lambda: [("file_upload", {"ref": re.search(r'file "Medical records[^"]*"[^\n]*\[(ref_\d+)\]', last).group(1), "path": wrong})]}
        return _resp("", steps[t]()) if t in steps else _resp("Done.")

    import cua_kit.llm_agent as llm

    real = llm.run_llm_agent
    monkeypatch.setattr("payer_claims_agent.agent.run_llm_agent", lambda **kw: real(**{**kw, "client": NS(chat=NS(completions=NS(create=create)))}))
    seen = []
    real_create = create

    def spy(**kw):
        seen.append(kw["messages"][-1]["content"] if isinstance(kw["messages"][-1]["content"], str) else "")
        return real_create(**kw)

    monkeypatch.setattr("payer_claims_agent.agent.run_llm_agent", lambda **kw: real(**{**kw, "client": NS(chat=NS(completions=NS(create=spy)))}))
    main(["--planner", "deepseek", "--approval", "approve", "--out", str(tmp_path)])
    r = json.loads((tmp_path / "result.json").read_text())
    assert any("outside the configured upload roots" in s for s in seen)
    assert r["outcomes"] == {"LPC-24054": "not sent"}  # nothing reached the payer for this claim
    assert not r["problems"]
