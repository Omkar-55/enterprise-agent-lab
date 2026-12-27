"""Web server for the outbound reminder demo: a campaign queue plus a simulated call.

You play the customer who picks up. The browser speaks the agent's lines and listens to you.

    uvicorn server:app --port 8002      # then open http://localhost:8002 in Chrome or Edge
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

load_dotenv()

from app.brains import LLMBrain, MockBrain, make_brain, take_turn  # noqa: E402
from app.data import DEMO_NOW, Ledger  # noqa: E402
from app.policy import can_call, plan_campaign  # noqa: E402
from app.session import CallSession  # noqa: E402

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="Payment Reminder Outbound Call")
CALLS: dict[str, tuple[CallSession, object]] = {}
DEFAULT_BRAIN = make_brain()


def _parse_now(now: str | None) -> datetime:
    if not now:
        return DEMO_NOW
    try:
        dt = datetime.fromisoformat(now)
    except ValueError as e:
        raise HTTPException(400, "now must be ISO 8601, e.g. 2026-12-29T19:30:00+05:30") from e
    return dt if dt.tzinfo else dt.replace(tzinfo=DEMO_NOW.tzinfo)


class Dial(BaseModel):
    account_id: str
    now: str | None = None
    mode: str | None = None


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/config")
def config() -> dict:
    return {"default_mode": DEFAULT_BRAIN.name, "model": getattr(DEFAULT_BRAIN, "model", None),
            "demo_now": DEMO_NOW.isoformat(),
            "accounts": {k: {"name": v["name"], "birth_year": v["birth_year"], "tz": v["tz"]} for k, v in Ledger().accounts.items()}}


@app.get("/api/plan")
def plan(now: str | None = None) -> dict:
    t = _parse_now(now)
    return {"now": t.isoformat(), "rows": plan_campaign(Ledger().accounts, t)}


@app.post("/api/calls")
def dial(body: Dial) -> dict:
    t = _parse_now(body.now)
    s = CallSession(account_id=body.account_id, now=t)
    if body.account_id not in s.ledger.accounts:
        raise HTTPException(404, "Unknown account")
    ok, reason = can_call(s.account, t)
    if not ok:  # the compliance gate is server-side; the UI can't bypass it
        raise HTTPException(403, f"Call blocked: {reason}")
    mode = body.mode or DEFAULT_BRAIN.name
    if mode == DEFAULT_BRAIN.name:
        brain = DEFAULT_BRAIN
    elif mode == "mock":
        brain = MockBrain()
    else:
        try:
            brain = LLMBrain()
        except Exception as e:
            raise HTTPException(400, f"LLM mode unavailable: {e}") from e
    CALLS[s.id] = (s, brain)
    return {"call_id": s.id, "opening": s.opening_line(), "mode": brain.name}


@app.post("/api/calls/{cid}/say")
def say(cid: str, body: Utterance) -> dict:
    if cid not in CALLS:
        raise HTTPException(404, "Unknown call")
    s, brain = CALLS[cid]
    if s.ended:
        raise HTTPException(409, "Call already ended")
    try:
        t = take_turn(brain, s, body.text)
    except Exception as e:
        raise HTTPException(502, f"Agent error: {type(e).__name__}: {e}") from e
    return {"reply": t.agent, "latency_ms": t.latency_ms, "tool_calls": [asdict(tc) for tc in t.tool_calls],
            "verified": s.rpc_verified, "ended": s.ended, "outcome": s.outcome()}


@app.post("/api/calls/{cid}/end")
def end(cid: str) -> dict:
    if cid not in CALLS:
        raise HTTPException(404, "Unknown call")
    s, _ = CALLS.pop(cid)
    s.ended = True
    return s.summary()
