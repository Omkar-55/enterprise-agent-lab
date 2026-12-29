"""Web server for live agent assist. The browser does speech-to-text (live mode) or plays a recorded call;
the server sees each utterance as text and returns the prompts for the agent's screen.

    uvicorn server:app --port 8007      # then open http://localhost:8007 in Chrome or Edge
"""

from __future__ import annotations

import uuid
from dataclasses import asdict
from pathlib import Path

import yaml
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

load_dotenv()

from app.engine import PLAYBOOK, AssistEngine, AssistState, KeywordIntents, make_detector  # noqa: E402
from app.llm import detect_provider, load_config, make_client  # noqa: E402
from app.summary import llm_summary, template_summary, wrap_up  # noqa: E402

ROOT = Path(__file__).parent
app = FastAPI(title="Live Agent Assist")
SESSIONS: dict[str, tuple[AssistState, AssistEngine]] = {}
CALLS = {c["id"]: c for c in (yaml.safe_load(f.read_text()) for f in [*sorted((ROOT / "calls").rglob("*.yaml")), *sorted((ROOT / "calls_hard").glob("*.yaml"))])}


class Start(BaseModel):
    detector: str | None = None


class Utterance(BaseModel):
    speaker: str = Field(pattern="^(agent|customer)$")
    text: str = Field(min_length=1, max_length=2000)
    t: float | None = None


def snapshot(s: AssistState) -> dict:
    return {"intents": [{"key": k, "label": PLAYBOOK["intents"][k]["label"]} for k in s.intents],
            "checklist": [{"key": d, "label": PLAYBOOK["disclosures"][d]["label"], "done": done} for d, done in s.required.items()],
            "fields": s.fields, "flags": s.flags, "complaint": s.complaint, "sentiment": s.sentiment, "escalated": s.escalated}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/calls")
def calls() -> dict:
    return {"default_detector": "llm" if detect_provider() else "keyword",
            "calls": [{"id": c["id"], "title": c["title"], "holdout": c["id"].startswith("holdout"), "hard": "category" in c, "turns": c["turns"]} for c in CALLS.values()]}


@app.post("/api/sessions")
def start(body: Start | None = None) -> dict:
    kind = (body.detector if body else None) or None
    try:
        det = KeywordIntents() if kind == "keyword" else make_detector("llm" if kind == "llm" else None)
    except Exception as e:
        raise HTTPException(400, f"LLM detector unavailable: {e}") from e
    sid = uuid.uuid4().hex[:10]
    SESSIONS[sid] = (AssistState(), AssistEngine(intents=det))
    return {"session_id": sid, "detector": det.name}


@app.post("/api/sessions/{sid}/utterance")
def utterance(sid: str, u: Utterance) -> dict:
    if sid not in SESSIONS:
        raise HTTPException(404, "Unknown session")
    s, eng = SESSIONS[sid]
    try:
        events = eng.on_utterance(s, u.speaker, u.text, u.t)
    except Exception as e:
        raise HTTPException(502, f"Assist error: {type(e).__name__}: {e}") from e
    return {"events": [asdict(e) for e in events], "stored_text": s.transcript[-1]["text"], "state": snapshot(s)}


@app.post("/api/sessions/{sid}/end")
def end(sid: str) -> dict:
    if sid not in SESSIONS:
        raise HTTPException(404, "Unknown session")
    s, eng = SESSIONS[sid]
    summary, source = template_summary(s), "template"
    if eng.intents.name == "llm":
        try:
            cfg = load_config()
            summary, source = llm_summary(s, make_client(cfg), cfg.model, cfg.extra_body), "llm"
        except Exception as e:  # keep the template summary rather than lose the wrap-up
            source = f"template (LLM failed: {type(e).__name__})"
    return {"wrap_up": wrap_up(s), "summary": summary, "summary_source": source}
