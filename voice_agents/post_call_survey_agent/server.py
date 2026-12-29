"""Web server for the survey caller. The browser handles speech; the server sees text.

    uvicorn server:app --port 8006      # then open http://localhost:8006 in Chrome or Edge
"""

from __future__ import annotations

import csv
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

load_dotenv()

from analyze import analyse, to_html  # noqa: E402
from app.brains import LLMBrain, MockBrain, make_brain, take_turn  # noqa: E402
from app.coder import KeywordCoder  # noqa: E402
from app.data import NOW, contacts  # noqa: E402
from app.policy import can_survey  # noqa: E402
from app.session import SurveyCall  # noqa: E402

ROOT = Path(__file__).parent
app = FastAPI(title="Post-Visit Survey Caller")
CALLS: dict[str, tuple[SurveyCall, object]] = {}
DEFAULT = make_brain()


class Start(BaseModel):
    mode: str | None = None
    job_id: str = "J-5101"


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/config")
def config() -> dict:
    rows = []
    for job, c in sorted(contacts().items()):
        ok, why = can_survey(c, NOW)
        rows.append({"job_id": job, "name": c["name"], "appliance": c["appliance"], "tech": c["tech"], "eligible": ok, "reason": why})
    return {"default_mode": DEFAULT.name, "now": f"{NOW:%a %d %b %Y, %H:%M} IST", "contacts": rows}


@app.post("/api/calls")
def start(body: Start | None = None) -> dict:
    body = body or Start()
    s = SurveyCall(job_id=body.job_id)
    if body.job_id not in s.book:
        raise HTTPException(404, "Unknown job")
    ok, why = can_survey(s.contact, s.now)
    if not ok:
        raise HTTPException(409, f"The dialer won't place this call: {why}")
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
    CALLS[s.id] = (s, brain)
    return {"call_id": s.id, "greeting": s.greeting(), "mode": brain.name}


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
            "ended": s.ended, "summary": s.summary() if s.ended else None}


@app.get("/report", response_class=HTMLResponse)
def report() -> str:
    rows = list(csv.DictReader((ROOT / "samples" / "responses.csv").open()))
    return to_html(analyse(rows, KeywordCoder()))
