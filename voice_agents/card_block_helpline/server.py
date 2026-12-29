"""Web server for the card block helpline. The browser handles speech; the server sees text.

    uvicorn server:app --port 8015      # then open http://localhost:8015 in Chrome or Edge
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
from app.data import BANK, C, NOW  # noqa: E402
from app.session import CardCall  # noqa: E402

ROOT = Path(__file__).parent
app = FastAPI(title="Card Block Helpline")
CALLS: dict[str, tuple[CardCall, object]] = {}
DEFAULT = make_brain()
NUMBERS = list(C["customers"]) + ["9900000000"]


class Start(BaseModel):
    mode: str | None = None
    caller_id: str | None = None


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


def record(s: CardCall) -> dict:
    st = s.st
    c = st["customers"].get(s.customer or "")
    return {"cardholder": c["name"] if c else None, "verified": s.verified,
            "cards": {k: v["status"] for k, v in c["cards"].items()} if c else {},
            "blocks": st["blocks"], "locks": st["locks"], "disputes": st["disputes"], "replacements": st["replacements"],
            "fraud_callbacks": st["fraud_callbacks"]}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/config")
def config() -> dict:
    return {"default_mode": DEFAULT.name, "bank": BANK, "now": NOW.strftime("%a %d %b %Y, %H:%M"), "numbers": NUMBERS,
            "customers": [{"phone": k, "name": c["name"], "birth_year": c["birth_year"], "pincode": c["pincode"],
                           "cards": {n: f"{v['kind']}, {v['status']}" for n, v in c["cards"].items()}} for k, c in C["customers"].items()]}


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
    s = CardCall(caller_id=body.caller_id or "9811100001")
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
