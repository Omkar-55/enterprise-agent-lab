"""Web server for the motor claims line. The browser handles speech; the server sees text.

    uvicorn server:app --port 8011      # then open http://localhost:8011 in Chrome or Edge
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
from app.data import INSURER, NOW, P  # noqa: E402
from app.session import ClaimCall  # noqa: E402
from app.tools import missing  # noqa: E402

ROOT = Path(__file__).parent
app = FastAPI(title="Motor Claim Intake")
CALLS: dict[str, tuple[ClaimCall, object]] = {}
DEFAULT = make_brain()


class Start(BaseModel):
    mode: str | None = None


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


def record(s: ClaimCall) -> dict:
    b = s.books
    return {"policy_no": s.policy_no, "details": s.details, "still_needed": missing(s) if s.policy_no else [],
            "claims": b["claims"], "tows": b["tows"], "callbacks": b["callbacks"], "safety": b["safety"]}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/config")
def config() -> dict:
    return {"default_mode": DEFAULT.name, "insurer": INSURER, "now": NOW.strftime("%a %d %b %Y, %H:%M"),
            "policies": [{"policy_no": k, "holder": p["holder"], "vehicle": p["vehicle"], "model": p["model"], "cover": p["cover"],
                          "status": p["status"], "mobile_last4": p["mobile"][-4:], "start": p["start"], "claims_this_year": p["claims_this_year"]}
                         for k, p in P["policies"].items()]}


@app.post("/api/calls")
def start(body: Start | None = None) -> dict:
    body = body or Start()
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
    s = ClaimCall()
    CALLS[s.id] = (s, brain)
    return {"call_id": s.id, "greeting": s.greeting(), "mode": brain.name, "record": record(s)}


@app.post("/api/calls/{cid}/say")
def say(cid: str, body: Utterance) -> dict:
    if cid not in CALLS:
        raise HTTPException(404, "Unknown call")
    s, brain = CALLS[cid]
    try:
        t = take_turn(brain, s, body.text)
    except Exception as e:
        raise HTTPException(502, f"Agent error: {type(e).__name__}: {e}") from e
    return {"reply": t.agent, "latency_ms": t.latency_ms, "tool_calls": [asdict(x) for x in t.tool_calls],
            "ended": s.ended, "record": record(s), "summary": s.summary() if s.ended else None}
