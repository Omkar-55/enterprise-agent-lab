"""Web server for the Hinglish refill line. The browser handles speech (Hindi or English); the server sees text.

    uvicorn server:app --port 8010      # then open http://localhost:8010 in Chrome or Edge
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
from app.data import AGENCY, G, NOW  # noqa: E402
from app.session import RefillCall  # noqa: E402

ROOT = Path(__file__).parent
app = FastAPI(title="Gas Refill Line (Hinglish)")
CALLS: dict[str, tuple[RefillCall, object]] = {}
DEFAULT = make_brain()


class Start(BaseModel):
    mode: str | None = None
    caller_id: str | None = "9876501201"     # "" or None = number not on file


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


def record(s: RefillCall) -> dict:
    b = s.books
    return {"consumer_no": s.consumer_no, "bookings": b["bookings"], "tickets": b["tickets"], "callbacks": b["callbacks"]}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/config")
def config() -> dict:
    return {"default_mode": DEFAULT.name, "agency": AGENCY, "now": NOW.strftime("%a %d %b %Y, %H:%M"),
            "price": G["cylinder"]["price"], "consumers": [
                {"consumer_no": k, "name": c["name"], "mobile": c["mobile"], "last_delivery": c["last_delivery"],
                 "used_this_year": c["used_this_year"], "kyc": c["kyc"], "open_booking": bool(c.get("open_booking"))}
                for k, c in G["consumers"].items()]}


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
    s = RefillCall(caller_id=body.caller_id or None)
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
    return {"reply": t.agent, "heard_as": t.heard_as, "latency_ms": t.latency_ms, "tool_calls": [asdict(x) for x in t.tool_calls],
            "ended": s.ended, "record": record(s), "summary": s.summary() if s.ended else None}
