"""Web server for the phone screen. The browser handles speech; the server sees text.

    uvicorn server:app --port 8008      # then open http://localhost:8008 in Chrome or Edge
"""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

load_dotenv()

from app.brains import LLMBrain, MockBrain, make_brain, take_turn  # noqa: E402
from app.data import PASS_SCORE, ROLES, candidates  # noqa: E402
from app.session import ScreenCall  # noqa: E402

ROOT = Path(__file__).parent
app = FastAPI(title="Candidate Phone Screen")
CALLS: dict[str, tuple[ScreenCall, object]] = {}
DEFAULT = make_brain()


class Start(BaseModel):
    mode: str | None = None
    candidate_id: str = "C-301"


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


def live(s: ScreenCall) -> dict:
    return {"role": ROLES[s.role]["title"], "answers": s.answers, "scorecard": s.scorecard(), "asked": s.asked,
            "protected_details_removed": s.protected_removed, "blocked_agent_lines": s.blocked_agent_lines,
            "notes": s.notes, "interview": s.interview}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/config")
def config() -> dict:
    return {"default_mode": DEFAULT.name, "pass_score": PASS_SCORE,
            "candidates": [{"id": k, "name": v["name"], "role": ROLES[v["role"]]["title"]} for k, v in candidates().items()],
            "roles": {k: {"title": r["title"], "location": r["location"],
                          "questions": [{"id": q["id"], "text": q["text"], "knockout": q.get("knockout", False), "points": q.get("points", 0)} for q in r["questions"]]}
                      for k, r in ROLES.items()}}


@app.post("/api/calls")
def start(body: Start | None = None) -> dict:
    body = body or Start()
    if body.candidate_id not in candidates():
        raise HTTPException(404, "Unknown candidate")
    mode = body.mode or DEFAULT.name
    if mode == DEFAULT.name:
        brain = DEFAULT
    elif mode == "mock":
        brain = MockBrain()
    else:
        try:
            brain = LLMBrain()
        except Exception as e:
            raise HTTPException(400, f"LLM mode unavailable: {e}") from e
    s = ScreenCall(candidate_id=body.candidate_id)
    CALLS[s.id] = (s, brain)
    return {"call_id": s.id, "greeting": s.greeting(), "mode": brain.name, "live": live(s)}


@app.post("/api/calls/{cid}/say")
def say(cid: str, body: Utterance) -> dict:
    if cid not in CALLS:
        raise HTTPException(404, "Unknown call")
    s, brain = CALLS[cid]
    if s.ended:
        raise HTTPException(409, "Call has ended")
    try:
        t = take_turn(brain, s, body.text)
    except Exception as e:
        raise HTTPException(502, f"Agent error: {type(e).__name__}: {e}") from e
    return {"reply": t.agent, "latency_ms": t.latency_ms, "tool_calls": [asdict(x) for x in t.tool_calls],
            "ended": s.ended, "live": live(s), "summary": s.summary() if s.ended else None}
