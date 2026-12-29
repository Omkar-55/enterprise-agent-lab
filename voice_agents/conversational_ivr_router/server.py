"""Web server for the conversational phone menu. The browser handles speech; the server routes.

    uvicorn server:app --port 8003      # then open http://localhost:8003 in Chrome or Edge
"""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

load_dotenv()

from app.classifier import LLMClassifier, NaiveBayesClassifier, make_classifier  # noqa: E402
from app.router import OUTAGES, CallState, Router, load_taxonomy  # noqa: E402

STATIC = Path(__file__).parent / "static"
TX = load_taxonomy()
DEFAULT = make_classifier(TX)
app = FastAPI(title="Conversational IVR Router")
CALLS: dict[str, tuple[CallState, Router]] = {}


class Start(BaseModel):
    classifier: str | None = None


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=500)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/config")
def config() -> dict:
    return {"default_classifier": DEFAULT.name, "threshold": TX["confidence_threshold"],
            "intents": {k: {"label": v["label"], "queue": v["queue"], "self_serve": v.get("self_serve"), "urgent": v.get("urgent", False)}
                        for k, v in TX["intents"].items()},
            "outage_pins": sorted(OUTAGES)}


@app.post("/api/calls")
def start(body: Start | None = None) -> dict:
    kind = (body.classifier if body else None) or DEFAULT.name
    if kind == DEFAULT.name:
        clf = DEFAULT
    elif kind == "naive_bayes":
        clf = NaiveBayesClassifier(TX)
    else:
        try:
            clf = LLMClassifier(TX)
        except Exception as e:
            raise HTTPException(400, f"LLM classifier unavailable: {e}") from e
    s, r = CallState(), Router(TX, clf)
    CALLS[s.id] = (s, r)
    return {"call_id": s.id, "greeting": r.greeting(), "classifier": clf.name}


@app.post("/api/calls/{cid}/say")
def say(cid: str, body: Utterance) -> dict:
    if cid not in CALLS:
        raise HTTPException(404, "Unknown call")
    s, r = CALLS[cid]
    before = len(s.decisions)
    try:
        reply = r.handle(s, body.text)
    except Exception as e:
        raise HTTPException(502, f"Router error: {type(e).__name__}: {e}") from e
    return {"reply": reply, "decisions": s.decisions[before:], "ended": s.ended, "outcome": s.outcome,
            "queue": s.queue, "handoff": s.handoff() if s.ended else None}
