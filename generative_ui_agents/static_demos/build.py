"""Record the featured demos as replayable sessions for the static (no-server) site.

    python build.py            # re-record every session and copy the renderer into kit/
    python build.py --check    # exit 1 if a recorded session or the kit copy is out of date

Each demo is driven through its real FastAPI app in mock mode (no model), exactly as the tests
do, and every turn's reply and A2UI messages are saved to sessions/<demo>.json. Streamed turns
(the long-running demos) are saved in order. Each demo runs in its own process because the demos'
module names overlap.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
KIT_FILES = ["renderer.js", "app.css"]

DEMOS = {
    "workspace_composer_agent": {
        "agent": "WorkspaceComposerAgent", "title": "Workspace composer",
        "blurb": "The model writes the whole screen; six checks stop a bad draft before anyone sees it.",
        "steps": [
            {"say": "Give me a screen for the escalation desk: open escalations I can assign, today's KPIs, and a way to page on-call."},
            {"press": "assign_escalation", "surface": "ws", "context": "first_escalation", "label": "Assign to me (first escalation)"},
            {"say": "Show today's orders by hour as a chart with the headline numbers."},
        ]},
    "incident_war_room_agent": {
        "agent": "IncidentWarRoomAgent", "title": "Incident war room",
        "blurb": "Alerts grouped into incidents, a suspect deploy, a typed-confirmation rollback and a gated status page.",
        "steps": [
            {"say": "Show alerts"},
            {"press": "declare", "surface": "triage", "context": "payments_cluster", "label": "Declare incident (payments)"},
            {"press": "rollback", "surface": "room", "context": {"confirm": "@CONFIRM"}, "label": "Run rollback (with the typed confirmation)"},
            {"press": "advance", "surface": "room", "label": "Advance 5 minutes (simulation)"},
            {"press": "draft_update", "surface": "room", "context": {"stage": ["Monitoring"]}, "label": "Redraft the status page for Monitoring"},
        ]},
    "bank_reconciliation_agent": {
        "agent": "BankReconciliationAgent", "title": "Bank reconciliation",
        "blurb": "A long run whose screen updates live; pause it, correct a rule in words, resume.",
        "steps": [
            {"say": "Start the reconciliation", "listen": {"pause_after": 3}},
            {"press": "pause", "label": "Pause", "from_stream": True},
            {"say": "Allow up to ₹50 short as bank charges"},
            {"say": "ACME PVT LTD is Acme Private Limited"},
            {"say": "Skip the salary lines, payroll is done separately"},
            {"press": "resume", "label": "Resume", "listen": {}},
        ]},
    "roadmap_planner_agent": {
        "agent": "RoadmapPlannerAgent", "title": "Roadmap planner",
        "blurb": "Customer signals to a RICE-scored quarter that fits team capacity; see what gets bumped and why.",
        "steps": [
            {"say": "Plan next quarter"},
            {"press": "pin", "context": {"id": "R2"}, "label": "Pin Single sign-on (SAML)"},
            {"say": "Mobile loses one engineer in February"},
            {"press": "drop", "context": {"id": "R7"}, "label": "Defer Public API v2"},
            {"press": "approve", "label": "Approve plan"},
        ]},
}


def record(name: str) -> dict:
    """Runs inside the demo's own process."""
    spec = DEMOS[name]
    d = ROOT / name
    sys.path[:0] = [str(ROOT), str(d)]
    os.environ["LLM_PROVIDER"] = "mock"
    os.chdir(d)
    from fastapi.testclient import TestClient
    import agent as A
    from a2ui_kit.server import create_app
    import inspect
    kwargs = {"delay": 0} if "delay" in inspect.signature(getattr(A, spec["agent"])).parameters else {}
    c = TestClient(create_app(getattr(A, spec["agent"])(**kwargs), d / "static"))
    sid, surfaces, data = "replay", {}, {}

    def apply(msgs):
        for m in msgs or []:
            if "createSurface" in m:
                s = m["createSurface"]["surfaceId"]
                surfaces[s.rsplit("-", 1)[0]] = s
                surfaces["_last"] = s
                data[s] = m["createSurface"].get("dataModel") or {}
            if "updateDataModel" in m:
                u = m["updateDataModel"]
                parts = [x for x in u.get("path", "/").split("/") if x]
                if not parts:
                    data[u["surfaceId"]] = u["value"]
                else:
                    node = data.setdefault(u["surfaceId"], {})
                    for k in parts[:-1]:
                        node = node.setdefault(k, {}) if isinstance(node, dict) else node[int(k)]
                    if isinstance(node, list):
                        node[int(parts[-1])] = u["value"]
                    else:
                        node[parts[-1]] = u["value"]

    def context(step):
        ctx = step.get("context") or {}
        if ctx == "first_escalation":
            return {"id": data[surfaces["ws"]]["data"]["escalations"][0]["id"]}
        if ctx == "payments_cluster":
            return {"cluster_id": next(x["id"] for x in data[surfaces["triage"]]["clusters"] if "payments" in x["headline"])}
        return {k: (getattr(A, v[1:]) if isinstance(v, str) and v.startswith("@") else v) for k, v in ctx.items()}

    def post(body):
        r = c.post("/api/turn", json={"sessionId": sid, **body})
        assert r.status_code == 200, r.text
        out = r.json()
        apply(out["messages"])
        return out

    def listen():
        events = []
        with c.stream("GET", f"/api/stream?sessionId={sid}") as r:
            for line in r.iter_lines():
                if line.startswith("data: "):
                    ev = json.loads(line[6:])
                    if ev.get("done"):
                        break
                    assert "error" not in ev, ev
                    apply(ev.get("messages"))
                    events.append({"reply": ev.get("reply", ""), "messages": ev.get("messages", [])})
        return events

    info = c.get("/api/info").json()
    steps, held, held_reply = [], [], ""
    for step in spec["steps"]:
        if step.get("from_stream"):
            # This press happened while the stream was running (recorded in the step before).
            user = {"action": step["press"], "context": {}, "label": step["label"]}
            out = {"reply": held_reply, "messages": []}
        elif "say" in step:
            user = {"message": step["say"]}
            out = post({"message": step["say"]})
        else:
            surface = surfaces[step.get("surface", "_last")]
            ctx = context(step)
            user = {"action": step["press"], "context": ctx, "label": step["label"]}
            out = post({"action": {"version": "1.0", "action": {
                "name": step["press"], "surfaceId": surface, "sourceComponentId": step["press"],
                "timestamp": "2026-12-29T10:00:00Z", "context": ctx}}, "dataModel": data.get(surface)})
        rec = {"user": user, "reply": out.get("reply", ""), "messages": out["messages"], "stream": []}
        if step.get("from_stream"):
            rec["stream"], held = held, []
        if "listen" in step:
            pause_after = step["listen"].get("pause_after")
            if pause_after:
                # Ask for a pause after `pause_after` batches, as a person would; the batches up to
                # there replay with this step, the rest replay after the Pause step.
                events = []
                with c.stream("GET", f"/api/stream?sessionId={sid}") as r:
                    for line in r.iter_lines():
                        if not line.startswith("data: "):
                            continue
                        ev = json.loads(line[6:])
                        if ev.get("done"):
                            break
                        apply(ev.get("messages"))
                        events.append({"reply": ev.get("reply", ""), "messages": ev.get("messages", [])})
                        if len(events) == pause_after:
                            pause = post({"action": {"version": "1.0", "action": {
                                "name": "pause", "surfaceId": surfaces["_last"], "sourceComponentId": "pause",
                                "timestamp": "2026-12-29T10:00:00Z", "context": {}}}, "dataModel": None})
                            assert pause["reply"].startswith("Pausing"), pause
                            held_reply = pause["reply"]
                rec["stream"], held = events[:pause_after], events[pause_after:]
            else:
                rec["stream"] = listen()
        steps.append(rec)
    return {"demo": name, "title": spec["title"], "blurb": spec["blurb"], "greeting": info["greeting"],
            "agentTitle": info["title"], "steps": steps}


def build(out_dir: Path) -> None:
    (out_dir / "sessions").mkdir(parents=True, exist_ok=True)
    (out_dir / "kit").mkdir(parents=True, exist_ok=True)
    for name in DEMOS:
        res = subprocess.run([sys.executable, str(Path(__file__)), "--record", name], capture_output=True, text=True,
                             check=True)
        session = json.loads(res.stdout)
        (out_dir / "sessions" / f"{name}.json").write_text(json.dumps(session, ensure_ascii=False, indent=1) + "\n",
                                                           encoding="utf-8")
    for f in KIT_FILES:
        shutil.copyfile(ROOT / "a2ui_kit" / "web" / f, out_dir / "kit" / f)
    (out_dir / "img").mkdir(parents=True, exist_ok=True)
    for name in DEMOS:
        shutil.copyfile(ROOT / name / "docs" / "screenshot.png", out_dir / "img" / f"{name}.png")


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--record":
        print(json.dumps(record(sys.argv[2]), ensure_ascii=False))
    elif "--check" in sys.argv:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            build(Path(tmp))
            stale = [p.relative_to(tmp).as_posix() for p in Path(tmp).rglob("*") if p.is_file()
                     and (HERE / p.relative_to(tmp)).read_bytes() != p.read_bytes()]
        if stale:
            print("Out of date (run python build.py):", ", ".join(stale))
            sys.exit(1)
        print("Static demos are up to date.")
    else:
        build(HERE)
        print("Recorded", ", ".join(DEMOS))
