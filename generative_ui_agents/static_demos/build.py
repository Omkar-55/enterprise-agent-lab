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
from html import escape as html_escape
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
KIT_FILES = ["renderer.js", "app.css"]
REPO = "https://github.com/Omkar-55/enterprise-agent-lab"
CODE = REPO + "/tree/main/generative_ui_agents/"
OG_IMAGE = "https://raw.githubusercontent.com/Omkar-55/enterprise-agent-lab/main/generative_ui_agents/static_demos/img/og.png"
TITLE = "Enterprise AI agent demos: five to click through in your browser"
DESCRIPTION = ("AI agents that answer with an interface, not just text: a roadmap planner, an A/B test readout, a live bank "
               "reconciliation and more, replayed on A2UI with no install. Plus voice, computer use, image and video, and agent skills.")
ORDER = ["roadmap_planner_agent", "experiment_readout_agent", "bank_reconciliation_agent", "workspace_composer_agent",
         "incident_war_room_agent"]
WHY = {
    "roadmap_planner_agent": "Start here if you plan products: pin what must ship and watch what gets bumped, with the reason.",
    "experiment_readout_agent": "An A/B test read out the careful way: split and peeking checks first, guardrails, then a decision.",
    "bank_reconciliation_agent": "A long job with a live screen: pause it, correct a rule in plain words, resume.",
    "workspace_composer_agent": "The model writes the whole screen; guardrails reject a bad draft before you see it.",
    "incident_war_room_agent": "One screen for an outage: grouped alerts, a suspect deploy, a typed-confirmation rollback.",
}

THEMES = [
    {"name": "Voice agents", "folder": "voice_agents", "items": [
        {"title": "Order support voice desk", "path": "voice_agents/order_support_voice_desk",
         "img": "order_support_voice_desk.jpg", "alt": "A verified caller returning a kettle within policy",
         "why": "Verifies the caller before any order detail, books returns within policy, hands off to a person when asked.",
         "score": "Scripted calls 25 of 25; calls it wasn't tuned on 4 of 10"},
        {"title": "Gas refill line (Hindi-English)", "path": "voice_agents/lpg_refill_hinglish_line",
         "img": "lpg_refill_hinglish_line.jpg", "alt": "A caller changes a refill slot in Hindi and English",
         "why": "Callers speak Hindi, English or both; replies match the caller's mix.",
         "score": "Scripted calls 22 of 22; calls it wasn't tuned on 8 of 10"},
    ]},
    {"name": "Computer use agents", "folder": "computer_use_agents", "items": [
        {"title": "Invoice entry agent", "path": "computer_use_agents/invoice_entry_agent",
         "img": "invoice_entry_agent.gif", "alt": "The agent keys a checked invoice into an old AP portal",
         "why": "Keys checked vendor invoices into a portal with no API; a person approves every submit.",
         "score": "Recovered from 10 of 11 planted failures"},
        {"title": "Access provisioning agent", "path": "computer_use_agents/access_provisioning_agent",
         "img": "access_provisioning_agent.gif", "alt": "Joiners and leavers carried out in two admin consoles",
         "why": "Joiners, movers and leavers in two SaaS consoles; planted instructions can't grant admin rights.",
         "score": "Recovered from 9 of 10 planted failures"},
    ]},
    {"name": "Image and video agents", "folder": "image_video_agents", "items": [
        {"title": "Claim photo triage", "path": "image_video_agents/claim_photo_triage",
         "img": "claim_photo_triage.jpg", "alt": "Reused claim photos caught after cropping, rotating and mirroring",
         "why": "Routes motor claims; catches reused photos even when cropped, rotated, mirrored or screenshotted.",
         "score": "Scenario eval 30 of 32, no risky claim fast-tracked"},
        {"title": "Dashboard screenshot QA", "path": "image_video_agents/dashboard_qa_agent",
         "img": "dashboard_qa_agent.jpg", "alt": "Dashboards marked send, fix or block",
         "why": "Blocks a dashboard with stale data or a filter left on, checking every number against the source.",
         "score": "Scenario eval 27 of 29"},
    ]},
    {"name": "Agent skills", "folder": "agent_skills", "items": [
        {"title": "Invoice three-way match", "path": "agent_skills/skills/invoice-three-way-match",
         "text": "$ python3 scripts/match.py --format md\nApprove: 1 invoice, INR 137,588  Hold: 5\nAIS-2026-1187  hold  DUPLICATE_NUMBER: same as AIS/2026/1187\nKP-5521        hold  QTY_OVER_RECEIPT: billed 3000 vs 2400",
         "why": "Which vendor invoices are safe to pay, against purchase orders and goods receipts.",
         "score": "New messy files: 2 of 5 before fixes, 5 of 5 after"},
        {"title": "Contract obligations", "path": "agent_skills/skills/contract-obligations",
         "text": "$ python3 scripts/obligations.py --format md\nAct now: CT-101 renews for 12 months; notice deadline was 2026-12-02\nCheck: CT-102 notice period has no supporting quote",
         "why": "Renewal and notice deadlines, with every extracted date checked against a quote from the contract.",
         "score": "New messy files: 2 of 5 before fixes, 5 of 5 after"},
    ]},
]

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
    "experiment_readout_agent": {
        "agent": "ExperimentReadoutAgent", "title": "Experiment readout",
        "blurb": "A/B test results to a decision: sample-ratio and peeking checks first, guardrails, intervals, a readout draft.",
        "steps": [
            {"say": "Read out the checkout test"},
            {"press": "open", "context": {"key": "pricing"}, "label": "Open the annual-plan pricing test"},
            {"say": "Can we ship the 'buy it again' row now?"},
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
    write_index(out_dir)
    (out_dir / "img").mkdir(parents=True, exist_ok=True)
    for name in DEMOS:
        shutil.copyfile(ROOT / name / "docs" / "screenshot.png", out_dir / "img" / f"{name}.png")


def meta(title: str, description: str) -> str:
    return f"""  <title>{title}</title>
  <meta name="description" content="{description}" />
  <meta property="og:type" content="website" />
  <meta property="og:title" content="{title}" />
  <meta property="og:description" content="{description}" />
  <meta property="og:image" content="{OG_IMAGE}" />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="627" />
  <meta name="twitter:card" content="summary_large_image" />"""


def demo_count() -> int:
    """Every demo folder in the theme (a folder with requirements.txt), not counting this site."""
    return sum(1 for r in ROOT.glob("*/requirements.txt") if r.parent.name not in (HERE.name, "hostile_model_checks"))


def theme_section() -> str:
    blocks = []
    for t in THEMES:
        items = []
        for it in t["items"]:
            pic = (f'<a href="{REPO}/tree/main/{it["path"]}" class="shot"><img src="img/themes/{it["img"]}" alt="{it["alt"]}" loading="lazy"></a>'
                   if "img" in it else f'<pre class="out">{html_escape(it["text"])}</pre>')
            items.append(f"""        <article class="mini">
          {pic}
          <div class="body"><h3><a href="{REPO}/tree/main/{it["path"]}">{it["title"]}</a></h3>
          <p>{it["why"]}</p><p class="score">{it["score"]}</p></div>
        </article>""")
        blocks.append(f"""    <section class="theme">
      <h2>{t["name"]} <a href="{REPO}/tree/main/{t["folder"]}">all of them →</a></h2>
      <div class="minis">
{chr(10).join(items)}
      </div>
    </section>""")
    return "\n".join(blocks)


def write_index(out_dir: Path) -> None:
    cards = []
    for n in ORDER:
        s = json.loads((out_dir / "sessions" / f"{n}.json").read_text(encoding="utf-8"))
        cards.append(f"""      <article class="card{' first' if n == ORDER[0] else ''}">
        <a href="play.html?d={n}" class="shot"><img src="img/{n}.png" alt="{s['title']} screen" loading="lazy"></a>
        <div class="body">
          <h2><a href="play.html?d={n}">{s['title']}</a></h2>
          <p>{WHY[n]}</p>
          <div class="links"><a class="go" href="play.html?d={n}">Play the recorded run ({len(s['steps'])} steps)</a>
          <a href="{CODE}{n}">See the code</a></div>
        </div>
      </article>""")
    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
{meta(TITLE, DESCRIPTION)}
  <link rel="stylesheet" href="kit/app.css" />
  <link rel="stylesheet" href="replay.css" />
  <style>body {{ display: block; height: auto; }}</style>
</head>
<body>
  <main class="gallery">
    <p class="kicker">Generative UI agents · enterprise-agent-lab</p>
    <h1>Agents that answer with an interface, not just text</h1>
    <p class="intro">Each agent builds the screen the job needs (a plan, a live reconciliation, an incident room) and updates it as the work moves.
    They speak <a href="https://a2ui.org/">A2UI</a>, Google's open protocol for agent-generated UI. Pick one below and click through; it takes about a minute. Further down are the voice, computer use, image and video, and skills demos.</p>
    <p class="cta"><a class="button" href="play.html?d={ORDER[0]}">Start with the roadmap planner →</a>
    <a href="{CODE}">All {demo_count()} demos and the code</a></p>
    <div class="cards">
{chr(10).join(cards)}
    </div>
    <h2 class="more">The other four themes</h2>
    <p class="intro">These run on your machine rather than in the browser. Each card links to the code and gives the honest score from its README;
    where there are two numbers, the second is on cases the agent wasn't tuned on.</p>
{theme_section()}
    <p class="foot"><b>What you're seeing above:</b> recorded offline runs. Each demo was driven through the real app in mock mode (no model), and every screen
    replays through the same A2UI renderer the live demos use. Nothing runs on a server here; to change the inputs, run a demo yourself from its code.
    The recordings are rebuilt from the code and checked in CI.</p>
  </main>
</body>
</html>
"""
    (out_dir / "index.html").write_text(html, encoding="utf-8")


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
