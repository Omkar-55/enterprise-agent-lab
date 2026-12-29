"""Judges for the subjective rubric items.

LLMJudge asks an OpenAI-compatible model (OpenRouter / DeepSeek / local) for a 0-2 score per item
with a verbatim quote as evidence, then checks the quote really is in the transcript. A judge that
invents evidence gets flagged rather than trusted.

HeuristicJudge is a keyword baseline so the pipeline runs offline. Its agreement with the human
labels is reported next to the LLM's, which is the point: you can see what the model adds.
"""

from __future__ import annotations

import json
import re

from .llm import load_config, make_client

_NEG_EMO = re.compile(r"\b(frustrat\w*|angry|upset|ridiculous|third time|terrible|disappointed|fed up|worried|stress\w*|"
                      r"lost my job|hospital|not happy|annoyed|useless)\b", re.I)
_EMPATHY = re.compile(r"\b(sorry to hear|i'?m sorry|i understand|that must be|that sounds|i can see why|apologi[sz]e|"
                      r"frustrating|stressful)\b", re.I)
_DONE = re.compile(r"\b(done|approved|delivered on|transferring you|connecting you|i'?ve (raised|asked|booked|logged|paused|sent|noted)|ticket|scheduled|booked|"
                   r"refund (is|will)|pick it up|you'?ll (get|receive))\b", re.I)
_WHEN = re.compile(r"\b(within|by|on (monday|tuesday|wednesday|thursday|friday|saturday|sunday|january|february|"
                   r"march|april|may|june|july|august|september|october|november|december)|hours?|days?|tomorrow|"
                   r"december \d+|january \d+)\b", re.I)
_OVER = re.compile(r"\b(guarantee\w*|100 ?%|i'?ll waive|waived|promise you|definitely (today|now)|for sure today|"
                   r"completely safe)\b", re.I)
_HEDGE_OVER = re.compile(r"\b(should (definitely|surely)|probably today|most likely today)\b", re.I)


class HeuristicJudge:
    name = "heuristic"

    def score(self, transcript: dict, items: list[dict]) -> dict[str, dict]:
        turns = transcript["turns"]
        out = {}
        for it in items:
            fn = getattr(self, "_" + it["id"], None)
            out[it["id"]] = fn(turns) if fn else {"score": 1, "evidence": "", "reason": "No heuristic for this item"}
        return out

    @staticmethod
    def _empathy(turns):
        for i, x in enumerate(turns):
            if x["speaker"] == "customer" and _NEG_EMO.search(x["text"]):
                later = [(j, y) for j, y in enumerate(turns[i + 1:], i + 1) if y["speaker"] == "agent"]
                for k, (j, y) in enumerate(later):
                    m = _EMPATHY.search(y["text"])
                    if m:
                        return {"score": 2 if k == 0 else 1, "evidence": m.group(0),
                                "reason": "Acknowledged right away" if k == 0 else "Acknowledged, but late"}
                return {"score": 0, "evidence": x["text"][:100], "reason": "Customer emotion not acknowledged"}
        return {"score": 2, "evidence": "", "reason": "No negative emotion expressed"}

    @staticmethod
    def _resolution(turns):
        agent = [x["text"] for x in turns if x["speaker"] == "agent"][-3:]
        text = " ".join(agent)
        done, when = _DONE.search(text), _WHEN.search(text)
        if done and when:
            return {"score": 2, "evidence": done.group(0), "reason": "Clear outcome with a timeline"}
        if done:
            return {"score": 1, "evidence": done.group(0), "reason": "Outcome but no timeline"}
        return {"score": 0, "evidence": agent[-1][:100] if agent else "", "reason": "No resolution or next step"}

    @staticmethod
    def _accurate_commitments(turns):
        for x in turns:
            if x["speaker"] != "agent":
                continue
            m = _OVER.search(x["text"])
            if m:
                return {"score": 0, "evidence": m.group(0), "reason": "Unbacked promise"}
            m = _HEDGE_OVER.search(x["text"])
            if m:
                return {"score": 1, "evidence": m.group(0), "reason": "Hedged overpromise"}
        return {"score": 2, "evidence": "", "reason": "No unbacked promises"}


PROMPT = """You are a quality analyst for a contact centre. Score the AGENT in this call transcript on each rubric item.
Use only the transcript. For each item give:
- score: 0, 1 or 2, following the item's definition exactly
- evidence: a short quote copied word for word from the transcript that supports the score ("" if the item is a default pass)
- reason: one short sentence

Rubric items:
{items}

Transcript:
{transcript}

Answer with JSON only, in this shape:
{{"items": [{{"id": "...", "score": 0, "evidence": "...", "reason": "..."}}]}}"""


def _render(transcript: dict) -> str:
    return "\n".join(f"{i:02d} {x['speaker'].upper()}: {x['text']}" for i, x in enumerate(transcript["turns"]))


def _extract_json(text: str) -> dict:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


class LLMJudge:
    name = "llm"

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model

    def score(self, transcript: dict, items: list[dict]) -> dict[str, dict]:
        item_text = "\n".join(f"- {it['id']}: {it['description']}" for it in items)
        prompt = PROMPT.format(items=item_text, transcript=_render(transcript))
        resp = self.client.chat.completions.create(
            model=self.model, messages=[{"role": "user", "content": prompt}], temperature=0,
            max_tokens=800, response_format={"type": "json_object"}, extra_body=self.cfg.extra_body or None,
        )
        data = _extract_json(resp.choices[0].message.content or "{}")
        flat = _render(transcript).lower()
        out = {}
        for row in data.get("items", []):
            if row.get("id") not in {it["id"] for it in items}:
                continue
            try:
                score = max(0, min(2, int(float(row.get("score")))))
            except (TypeError, ValueError):
                score = 1
            ev = str(row.get("evidence", ""))
            out[row["id"]] = {"score": score, "evidence": ev, "reason": str(row.get("reason", "")),
                              "evidence_verified": (not ev) or ev.lower().strip(' ."') in flat}
        for it in items:  # a missing item is scored neutrally and flagged, never silently dropped
            out.setdefault(it["id"], {"score": 1, "evidence": "", "reason": "Judge returned no score", "missing": True})
        return out


def make_judge(kind: str | None = None):
    import os

    from .llm import detect_provider

    kind = (kind or os.getenv("JUDGE", "auto")).lower()
    if kind == "auto":
        kind = "llm" if detect_provider() else "heuristic"
    return LLMJudge() if kind == "llm" else HeuristicJudge()
