"""Mock-mode tests. A 200 from /api/turn means the official a2ui-core STRICT
validator accepted every message (including the mixed-catalog surface)."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]
os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from a2ui_kit.llm import LLM, LLMError  # noqa: E402
from a2ui_kit.server import Session, create_app  # noqa: E402
from agent import SalesInsightsAgent  # noqa: E402
from planner import llm_query, rule_query  # noqa: E402
from semantic import Query, previous, run  # noqa: E402


def test_rule_queries():
    q = rule_query("How did revenue do by region last quarter?")
    assert (q.metric, q.group_by, q.period) == ("revenue", "region", "2026-Q3")
    q = rule_query("Quick commerce trend this year")
    assert (q.group_by, q.period, q.chart, q.filters["channel"]) == ("month", "2026", "line", ["Quick Commerce"])
    q = rule_query("Which channel has the best margin in Q4?")
    assert (q.metric, q.group_by) == ("gross_margin_pct", "channel")
    q = rule_query("units by region for South")
    assert q.group_by == "month"  # one region selected -> show its trend instead of a single bar


def test_semantic_numbers_are_consistent():
    total = run(Query(metric="revenue", group_by="region", period="2026-Q4"))
    assert abs(total.total - sum(g["value"] for g in total.groups)) < 1
    assert previous("2026-Q4") == "2026-Q4".replace("2026", "2025")
    assert previous("2025") is None
    east = run(Query(metric="revenue", group_by="month", period="2026", filters={"region": ["East"], "channel": [], "category": []}))
    assert len(east.groups) == 12
    # The synthetic data has an East distributor problem in H2 2026.
    h1 = sum(g["value"] for g in east.groups[:6])
    h2 = sum(g["value"] for g in east.groups[6:])
    assert h2 < h1 * 1.05


def test_question_then_filter_update():
    c = TestClient(create_app(SalesInsightsAgent(), HERE / "static"))
    r = c.post("/api/turn", json={"sessionId": "s", "message": "How did revenue do by region last quarter?"})
    assert r.status_code == 200, r.text
    msgs = r.json()["messages"]
    surface = msgs[0]["createSurface"]
    comps = {c["id"]: c for c in surface["components"]}
    assert comps["chart"]["component"] == "VegaChart" and "@catalogId" in comps["chart"]
    assert comps["k_total"]["component"] == "KpiTile"
    assert surface["dataModel"]["kpi"]["total"].startswith("₹")
    assert len(surface["dataModel"]["table"]["rows"]) == 4

    query = dict(surface["dataModel"]["query"])
    query.update(metric=["gross_margin_pct"], group_by=["channel"], region=["South"])
    action = {"version": "1.0", "action": {"name": "apply_filters", "surfaceId": surface["surfaceId"],
                                           "sourceComponentId": "apply", "timestamp": "2026-12-27T10:00:00Z",
                                           "context": {"query": query}}}
    r = c.post("/api/turn", json={"sessionId": "s", "action": action})
    assert r.status_code == 200, r.text
    kinds = [next(k for k in m if k != "version") for m in r.json()["messages"]]
    assert kinds == ["updateComponents", "updateDataModel"]  # layout is not re-sent
    data = r.json()["messages"][1]["updateDataModel"]["value"]
    assert data["kpi"]["total"].endswith("%")
    assert "South" in data["title"]


def test_unknown_surface_and_first_turn_action():
    c = TestClient(create_app(SalesInsightsAgent(), HERE / "static"))
    action = {"version": "1.0", "action": {"name": "apply_filters", "surfaceId": "nope", "sourceComponentId": "apply",
                                           "timestamp": "2026-12-27T10:00:00Z", "context": {}}}
    r = c.post("/api/turn", json={"sessionId": "fresh", "action": action})
    assert r.status_code == 200
    assert r.json()["messages"] == []


class FakeLLM(LLM):
    def __init__(self, reply):
        super().__init__(provider="fake", model="scripted")
        self.reply = reply

    @property
    def is_mock(self):
        return False

    def complete_json(self, system, user, schema):
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_llm_query_is_normalised():
    q = llm_query(FakeLLM({"metric": "profit", "group_by": "store", "period": "2031-Q9",
                           "region": ["South", "Atlantis"], "channel": [], "category": [], "compare_previous": True}), "x")
    assert (q.metric, q.period, q.filters["region"]) == ("revenue", "2026-Q4", ["South"])


def test_llm_failure_falls_back_to_rules():
    agent = SalesInsightsAgent()
    session = Session(id="f")
    turn = agent.handle(session, FakeLLM(LLMError("402 payment required")), "revenue by channel", None, None)
    assert any("used rules instead" in n for n in turn.notes)
    assert session.validator.check(turn.messages) == []
