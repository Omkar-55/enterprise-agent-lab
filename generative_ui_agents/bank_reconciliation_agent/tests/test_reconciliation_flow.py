"""Mock-mode tests. Every turn and every streamed batch goes through a2ui-core
STRICT validation; a 200 or a streamed event means it passed."""

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM  # noqa: E402
from a2ui_kit.server import create_app  # noqa: E402
from agent import BankReconciliationAgent  # noqa: E402
from intake import llm_correction, rule_correction  # noqa: E402
from recon import Rules, data, match_line  # noqa: E402

NARR = [b.narration for b in data()[1]]


class Client:
    def __init__(self, sid="t"):
        self.c = TestClient(create_app(BankReconciliationAgent(delay=0), HERE / "static"))
        self.sid, self.surface, self.data, self.replies = sid, None, None, []

    def _apply(self, out):
        for m in out.get("messages") or []:
            if "createSurface" in m:
                self.surface, self.data = m["createSurface"]["surfaceId"], m["createSurface"]["dataModel"]
            if "updateDataModel" in m:
                self.data = m["updateDataModel"]["value"]
        if out.get("reply"):
            self.replies.append(out["reply"])

    def say(self, text):
        return self._post({"message": text})

    def press(self, name):
        return self._post({"action": {"version": "1.0", "action": {
            "name": name, "surfaceId": self.surface, "sourceComponentId": name,
            "timestamp": "2026-12-31T18:00:00Z", "context": {}}}, "dataModel": self.data})

    def _post(self, body):
        r = self.c.post("/api/turn", json={"sessionId": self.sid, **body})
        assert r.status_code == 200, r.text
        out = r.json()
        self._apply(out)
        return out

    def listen(self, pause_after=None):
        """Read the event stream; optionally press Pause after that many batches."""
        events = []
        with self.c.stream("GET", f"/api/stream?sessionId={self.sid}") as r:
            assert r.status_code == 200
            assert r.headers["content-type"].startswith("text/event-stream")
            for line in r.iter_lines():
                if not line.startswith("data: "):
                    continue
                ev = json.loads(line[6:])
                assert "error" not in ev, ev
                events.append(ev)
                if ev.get("done"):
                    break
                self._apply(ev)
                if pause_after and len(events) == pause_after:
                    assert self.press("pause")["reply"] == "Pausing after this batch."
        return events


def outcomes(rules):
    ledger, bank = data()
    open_, today, out = {x.id: x for x in ledger}, [], {}
    for b in bank:
        o = match_line(b, open_, today, rules)
        out[b.id] = o
        if o.status == "matched":
            today.append((b.day, b.narration, b.amount))
    return out, open_


def test_rules_alone_and_with_the_controllers_corrections():
    out, open_ = outcomes(Rules())
    kinds = [o.kind for o in out.values()]
    assert len(out) == 47 and kinds.count("exact") == 30 and kinds.count("split") == 2
    assert kinds.count("duplicate") == 1 and kinds.count("short") == 4
    out, open_ = outcomes(Rules(tolerance=50, aliases={"ACME PVT LTD": "Acme Private Limited"}, exclude=["SALARY"]))
    excs = sorted(i for i, o in out.items() if o.status == "exception")
    assert excs == ["B13", "B24", "B38"]  # duplicate, a refund credit, an unknown cheque
    assert out["B13"].kind == "duplicate"
    assert sum(o.charge for o in out.values()) == 135
    assert sorted(open_) == ["INV-5144", "INV-5145"]  # not paid yet


def test_a_duplicate_is_never_matched_even_under_generous_rules():
    out, _ = outcomes(Rules(tolerance=500, aliases={"HARBOR FREIGHT MOVERS": "Harbor Freight Movers"}))
    assert out["B13"].status == "exception" and out["B13"].kind == "duplicate"


def test_reading_corrections():
    assert rule_correction("Allow up to ₹50 short as bank charges", NARR).amount == 50
    c = rule_correction("ACME PVT LTD is Acme Private Limited", NARR)
    assert (c.kind, c.bank_name, c.vendor) == ("alias", "ACME PVT LTD", "Acme Private Limited")
    assert rule_correction("Skip the salary lines, payroll is done separately", NARR).keyword == "SALARY"
    assert rule_correction("what's the weather", NARR).kind == ""


class FakeLLM(LLM):
    def __init__(self, out):
        super().__init__(provider="fake", model="scripted")
        self.out = out

    def complete_json(self, system, user, schema, **kw):
        return self.out


def test_a_model_cannot_invent_an_amount_a_name_or_a_keyword():
    c = llm_correction(FakeLLM({"kind": "tolerance", "amount": 5000, "bank_name": "", "vendor": "", "keyword": ""}),
                       "accept bank charges of fifty", NARR)
    assert c.kind == "tolerance" and c.amount is None
    c = llm_correction(FakeLLM({"kind": "alias", "amount": None, "bank_name": "GLOBEX", "vendor": "Bluefin Logistics",
                                "keyword": ""}), "GLOBEX is Bluefin", NARR)
    assert c.bank_name == ""  # not on the statement
    c = llm_correction(FakeLLM({"kind": "exclude", "amount": None, "bank_name": "", "vendor": "", "keyword": "RENT"}),
                       "skip rent", NARR)
    assert c.keyword == ""


def test_stream_pause_correct_resume_end_to_end():
    c = Client()
    out = c.say("Start the reconciliation")
    assert out["stream"] is True and c.data["status"] == "Running" and c.data["kpi"]["done"] == "0 of 47"

    events = c.listen(pause_after=2)
    # The test client reads one event ahead, so the batch already under way when Pause lands
    # (B09-B12) still finishes: three batches, the pause turn, done.
    assert len(events) == 5
    assert events[-2]["reply"].startswith("Paused after B12")
    assert c.data["status"] == "Paused" and c.data["kpi"]["done"] == "12 of 47"
    assert c.data["log"][0]["line"].startswith("**B12**")

    assert c.say("Can we check B13 again?")["reply"].startswith("I can take three kinds of correction")
    held = c.say("Never skip the cheque line")["reply"]
    assert held.startswith("I haven't changed anything") and '"never"' in held
    assert "₹500" in c.say("Allow up to ₹900 short as bank charges")["reply"]
    reply = c.say("Allow up to ₹50 short as bank charges")["reply"]
    assert reply.startswith("Rule added: shortfalls up to ₹50") and "2 earlier exceptions" in reply and "1 now clears" in reply
    c.say("ACME PVT LTD is Acme Private Limited")
    c.say("Skip the salary lines, payroll is done separately")
    assert any("Excluded (added by you)" in r["rule"] for r in c.data["rules"])

    out = c.press("resume")
    assert out["reply"] == "Resuming from B13." and out["stream"] is True
    assert c.data["status"] == "Paused"  # the surface updates once the stream starts
    events = c.listen()
    assert events[-1] == {"done": True}
    final = c.replies[-1]
    assert final.startswith("Done: 41 of 47 lines matched, 3 excluded, 3 for a person") and "Nothing has been posted" in final
    assert c.data["status"] == "Done" and c.data["kpi"]["exceptions"] == "3"
    heads = [e["head"] for e in c.data["exceptions"]]
    assert sum("Not paid yet" in h for h in heads) == 2 and heads[0].startswith("**B13 · Possible duplicate**")
    assert c.data["journal"].startswith("Bank charges journal (draft, not posted): debit Bank charges ₹135")


def test_running_without_a_pause_and_guards():
    c = Client("g")
    assert c.c.get("/api/stream?sessionId=nobody").status_code == 404
    assert c.say("hello")["reply"].startswith('Say "Start the reconciliation"')
    c.say("Start the reconciliation")
    assert c.say("Allow ₹50 bank charges")["reply"].startswith("I'm still running")
    assert c.press("resume")["reply"] == "It's already running."
    c.listen()
    assert c.replies[-1].startswith("Done: 32 of 47 lines matched, 0 excluded, 15 for a person")
    assert c.press("pause")["reply"] == "Nothing is running."
    reply = c.say("Allow up to ₹50 short as bank charges")["reply"]  # corrections still work after the end
    assert "now clear" in reply and reply.count("Done:") == 1
    old = c.surface
    c.say("Restart the reconciliation")
    assert c.surface != old
    c.surface = old
    assert c.press("pause")["reply"] == "That reconciliation screen is out of date."
