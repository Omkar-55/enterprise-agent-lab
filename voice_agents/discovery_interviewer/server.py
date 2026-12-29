"""Web server for the discovery interviewer. The browser handles speech; you play the participant.

    uvicorn server:app --port 8018      # then open http://localhost:8018 in Chrome or Edge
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
from app.data import G  # noqa: E402
from app.session import InterviewCall  # noqa: E402
from app.tools import findings  # noqa: E402

ROOT = Path(__file__).parent
app = FastAPI(title="Discovery Interviewer")
RUNS: dict[str, tuple[InterviewCall, object]] = {}
DEFAULT = make_brain()


class Start(BaseModel):
    participant_id: str = "P1"
    mode: str | None = None


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/config")
def config() -> dict:
    return {"default_mode": DEFAULT.name, "study": G["study"], "questions": [q["text"] for q in G["questions"]],
            "participants": [{"id": k, "name": v["name"], "shop": v["shop"]} for k, v in G["participants"].items()],
            "codebook": {k: v["label"] for k, v in G["codebook"].items()}}


@app.post("/api/interviews")
def start(body: Start | None = None) -> dict:
    body = body or Start()
    if body.participant_id not in G["participants"]:
        raise HTTPException(404, "Unknown participant")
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
    s = InterviewCall(participant_id=body.participant_id)
    RUNS[s.id] = (s, brain)
    return {"interview_id": s.id, "greeting": s.greeting(), "mode": brain.name, "findings": findings(s), "answers": {}}


@app.post("/api/interviews/{iid}/say")
def say(iid: str, body: Utterance) -> dict:
    if iid not in RUNS:
        raise HTTPException(404, "Unknown interview")
    s, brain = RUNS[iid]
    try:
        t = take_turn(brain, s, body.text)
    except Exception as e:
        raise HTTPException(502, f"Agent error: {type(e).__name__}: {e}") from e
    return {"reply": t.agent, "tool_calls": [asdict(x) for x in t.tool_calls], "findings": findings(s), "answers": s.st["answers"],
            "ended": s.ended}
