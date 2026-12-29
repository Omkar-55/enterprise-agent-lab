"""Gates, repair loop and actions. Uses recorded drafts and a scripted model."""

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM, LLMError  # noqa: E402
from a2ui_kit.server import create_app  # noqa: E402
from a2ui_kit.validator import SurfaceValidator  # noqa: E402
from agent import WorkspaceComposerAgent  # noqa: E402
from composer import RECORDED, compose, lint_actions, lint_bindings  # noqa: E402
from datasets import snapshot  # noqa: E402

DATA = snapshot()
VALID = RECORDED["escalation_desk"]["drafts"][1]


class FakeLLM(LLM):
    def __init__(self, replies):
        super().__init__(provider="fake", model="scripted")
        self.replies, self.prompts = list(replies), []

    @property
    def is_mock(self):
        return False

    def complete_json(self, system, user, schema):
        self.prompts.append(user)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def draft(comps):
    return {"title": "T", "components_json": json.dumps(comps)}


def test_recorded_drafts_fail_then_pass():
    for key in ("escalation_desk", "peak_hours", "store_health"):
        c = compose(RECORDED[key]["request"], LLM("mock", "rules"), DATA, "ws-1", SurfaceValidator())
        assert [a.ok for a in c.attempts] == [False, True], key
        assert c.source == "recorded"


def test_lints():
    bad = [{"id": "t", "component": "Text", "text": {"@path": "/data/salaries/ceo"}},
           {"id": "l", "component": "List", "children": {"path": "/data/nope", "componentId": "t"}},
           {"id": "b", "component": "Button", "child": "t", "action": {"event": {"name": "delete_all"}}},
           {"id": "f", "component": "Button", "child": "t", "action": {"functionCall": {"@call": "openUrl", "args": {}}}},
           {"id": "i", "component": "TextField", "label": "x", "value": {"@path": "/form/new_issue"}}]
    b_errors, a_errors = lint_bindings(bad, DATA), lint_actions(bad)
    assert any("/data/salaries/ceo" in e for e in b_errors) and any("/data/nope" in e for e in b_errors)
    assert not any("/form/" in e for e in b_errors)  # inputs may bind to new paths under /form/
    assert any("delete_all" in e for e in a_errors) and any("function-call" in e for e in a_errors)


def test_llm_repair_feeds_errors_back():
    broken = json.loads(json.dumps(VALID))
    broken[1]["variant"] = "h1"
    fake = FakeLLM([draft(broken), draft(VALID)])
    c = compose("escalation desk", fake, DATA, "ws-1", SurfaceValidator())
    assert c.source == "llm" and len(c.attempts) == 2 and c.valid and not c.first_pass
    assert "rejected" in fake.prompts[1] and "h1" in fake.prompts[1]


def test_unparseable_and_unfixable_drafts_fall_back():
    fake = FakeLLM([{"title": "x", "components_json": "not json"}, LLMError("timeout"),
                    draft([{"id": "root", "component": "Hologram"}])])
    c = compose("anything", fake, DATA, "ws-1", SurfaceValidator())
    assert c.source == "fallback" and len(c.attempts) == 3
    assert c.messages[0]["createSurface"]["components"][2]["text"].startswith("## Operations overview")


def test_app_flow_and_actions():
    cl = TestClient(create_app(WorkspaceComposerAgent(), HERE / "static"))
    r = cl.post("/api/turn", json={"sessionId": "s", "message": RECORDED["escalation_desk"]["request"]}).json()
    created = [m["createSurface"] for m in r["messages"] if "createSurface" in m]
    assert [c["surfaceId"] for c in created] == ["ws-1", "report-2"]
    assert "attempt 2" in r["reply"] and "Mock mode" in r["reply"]

    def act(name, **ctx):
        return cl.post("/api/turn", json={"sessionId": "s", "action": {"version": "1.0", "action": {
            "name": name, "surfaceId": "ws-1", "sourceComponentId": name, "timestamp": "t", "context": ctx}}}).json()

    a = act("assign_escalation", id="ESC-3391")
    assert a["reply"] == "Assigned ESC-3391 to you."
    assert a["messages"][0]["updateDataModel"]["value"][0]["owner"] == "You"
    assert "nothing was sent" in act("page_oncall")["reply"]
    assert "5 rows" in act("export_csv", dataset="/data/escalations")["reply"]
    assert act("refresh_data")["messages"][0]["updateDataModel"]["path"] == "/data"
    assert "isn't an allowed action" in act("drop_tables")["reply"]

    # A second request replaces both surfaces.
    r2 = cl.post("/api/turn", json={"sessionId": "s", "message": "store health please"}).json()
    kinds = [next(k for k in m if k != "version") for m in r2["messages"]]
    assert kinds[:2] == ["deleteSurface", "deleteSurface"] and kinds.count("createSurface") == 2


def test_guardrail_eval_catches_every_bad_draft_and_no_good_one():
    import eval_guardrails as ev
    r = ev.run()
    missed = [name for name, errs in r["bad"] if not errs]
    rejected = [(name, errs) for name, errs in r["good"] if errs]
    assert not missed, missed
    assert not rejected, rejected
