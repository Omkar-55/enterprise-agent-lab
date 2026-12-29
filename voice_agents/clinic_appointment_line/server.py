"""Web server for the clinic appointment line. The browser handles speech; the server sees text.

    uvicorn server:app --port 8013      # then open http://localhost:8013 in Chrome or Edge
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
from app.data import C, CLINIC, NOW  # noqa: E402
from app.session import ClinicCall  # noqa: E402

ROOT = Path(__file__).parent
app = FastAPI(title="Clinic Appointment Line")
CALLS: dict[str, tuple[ClinicCall, object]] = {}
DEFAULT = make_brain()
NUMBERS = sorted({p["phone"] for p in C["patients"].values()})


class Start(BaseModel):
    mode: str | None = None
    caller_id: str | None = None


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


def record(s: ClinicCall) -> dict:
    st = s.st
    who = st["patients"].get(s.patient_id, {}).get("name") if s.patient_id else None
    return {"patient": who, "bookings": st["bookings"], "cancellations": st["cancellations"], "emergencies": st["emergencies"],
            "registrations": st["registrations"], "messages": st["messages"]}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/config")
def config() -> dict:
    return {"default_mode": DEFAULT.name, "clinic": CLINIC, "now": NOW.strftime("%a %d %b %Y, %H:%M"), "numbers": NUMBERS + ["9900033099"],
            "doctors": [{"id": k, **v} for k, v in C["doctors"].items()],
            "patients": [{"id": k, "name": p["name"], "birth_year": p["birth_year"], "phone": p["phone"],
                          "appointments": p["appointments"]} for k, p in C["patients"].items()]}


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
    s = ClinicCall(caller_id=body.caller_id or "9900033011")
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
