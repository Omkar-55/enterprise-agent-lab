"""The live assist engine. It sees each utterance as it is transcribed and returns events for the agent's screen.

Events:
  intent         a new customer need, with knowledge cards
  card           a knowledge card for something the customer just asked
  field          a CRM field captured (account, reading, PIN, date, amount)
  checklist      a required disclosure for the active intents (and later, done)
  vulnerability  a vulnerability signal, with what to do (never registers anyone by itself)
  complaint      dissatisfaction heard: log a complaint on this call
  complaint_logged
  escalation     sentiment has dropped for three customer turns, or abuse
  pii            a card number was spoken; the stored transcript is masked
  silence        long dead air
  missing        the agent is closing the call with required disclosures not yet said
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from .entities import extract, mask_cards
from .retrieval import KB

ROOT = Path(__file__).resolve().parents[1]
PLAYBOOK = yaml.safe_load((ROOT / "playbook.yaml").read_text())
_CLOSING = re.compile(r"\b(anything else|is there anything|have a (good|great|nice) (day|evening)|thank you for calling|thanks for calling|goodbye|bye now)\b", re.I)
_COMPLAINT_LOGGED = re.compile(r"\b(complaint reference|logged (a|your|the) complaint|raised a complaint|cmp-\d{4}-\d{3,4})\b", re.I)
_FILLER = re.compile(r"\b(um+|uh+|erm*|hmm+|you know)\b", re.I)
_LIKE_KEEP = {"would", "i'd", "feel", "look", "looks", "sound", "sounds", "smell", "smells", "just", "you'd", "we'd"}


def strip_fillers(text: str) -> str:
    """Speech fillers out before phrase matching: "14 days um to cancel" still counts as said."""
    words = _FILLER.sub(" ", text).split()
    out = [w for i, w in enumerate(words) if not (w.lower() == "like" and (i == 0 or words[i - 1].lower() not in _LIKE_KEEP))]
    return " ".join(out)
_QUESTION = re.compile(r"\?|^(how|what|when|why|can|will|do|does|is|are)\b", re.I)


_GAP = r"\s+(?:(?:um|uh|er|so|like|you know|i mean)\s+)?"   # a speech filler may sit between a phrase's words


def _has(text: str, phrases: list[str]) -> str | None:
    t = text.lower().replace("’", "'")
    for p in phrases:
        pat = _GAP.join(re.escape(w) for w in p.lower().split())
        if re.search(rf"(?<![\w']){pat}(?![\w'])", t):
            return p
    return None


def _matches(text: str, spec: dict, words_key: str = "keywords") -> bool:
    """A playbook entry matches on an exact phrase, or on one of its broader patterns (families of wordings)."""
    if _has(text, spec.get(words_key, [])):
        return True
    t = text.lower().replace("’", "'")
    return any(re.search(p, t) for p in spec.get("patterns", []))


@dataclass
class Event:
    type: str
    key: str
    text: str
    turn: int
    data: dict = field(default_factory=dict)


@dataclass
class AssistState:
    today: date = date(2026, 12, 29)
    turn: int = -1
    last_t: float | None = None
    intents: list[str] = field(default_factory=list)
    fields: dict = field(default_factory=dict)
    required: dict = field(default_factory=dict)      # disclosure -> done?
    flags: list[str] = field(default_factory=list)
    complaint: str | None = None                       # None | "open" | "logged"
    sentiment: list[float] = field(default_factory=list)
    escalated: bool = False
    shown_cards: set = field(default_factory=set)
    transcript: list[dict] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    missing_warned: set = field(default_factory=set)
    asked: str | None = None                           # what the agent just asked for, to label a bare number


class KeywordIntents:
    """Fast and explainable; misses needs phrased in words it hasn't seen (see the held-out replays)."""

    name = "keyword"

    def detect(self, text: str, active: list[str]) -> list[str]:
        return [k for k, spec in PLAYBOOK["intents"].items() if k not in active and _matches(text, spec)]


class LLMIntents:
    """Asks the model which playbook intents a customer utterance expresses. Unknown keys are dropped."""

    name = "llm"

    def __init__(self, client, model: str, extra_body: dict | None = None):
        self.client, self.model, self.extra_body = client, model, extra_body or None
        self.menu = "\n".join(f"- {k}: {v['label']}" for k, v in PLAYBOOK["intents"].items())

    def detect(self, text: str, active: list[str]) -> list[str]:
        import json

        msg = self.client.chat.completions.create(
            model=self.model, temperature=0, max_tokens=60, extra_body=self.extra_body, response_format={"type": "json_object"},
            messages=[{"role": "system", "content": "A customer of an energy supplier said the line below on a support call. "
                       "Which of these needs does it express? Only list needs the customer states or clearly implies.\n"
                       f"{self.menu}\nReply as JSON: {{\"intents\": [...]}}"},
                      {"role": "user", "content": text}]).choices[0].message
        try:
            found = json.loads(msg.content or "{}").get("intents", [])
        except json.JSONDecodeError:
            return []
        return [k for k in dict.fromkeys(found) if k in PLAYBOOK["intents"] and k not in active]


def make_detector(kind: str | None = None):
    import os

    from .llm import detect_provider, load_config, make_client

    kind = (kind or os.getenv("AGENT_MODE", "auto")).lower()
    if kind == "auto":
        kind = "llm" if detect_provider() else "mock"
    if kind != "llm":
        return KeywordIntents()
    cfg = load_config()
    return LLMIntents(make_client(cfg), cfg.model, cfg.extra_body)


class AssistEngine:
    def __init__(self, kb: KB | None = None, intents=None):
        self.kb = kb or KB()
        self.pb = PLAYBOOK
        self.intents = intents or KeywordIntents()

    def on_utterance(self, s: AssistState, speaker: str, text: str, t: float | None = None) -> list[Event]:
        s.turn += 1
        ev: list[Event] = []

        def emit(type_, key, msg, **data):
            e = Event(type_, key, msg, s.turn, data)
            ev.append(e)
            s.events.append(e)

        if t is not None and s.last_t is not None and t - s.last_t >= self.pb["silence_seconds"]:
            emit("silence", "dead_air", f"{int(t - s.last_t)} seconds of silence. Let the customer know what you're doing, or offer a callback.")
        if t is not None:
            s.last_t = t

        stored, had_card = mask_cards(text)
        if had_card:
            who = "You read out" if speaker == "agent" else "The customer said"
            emit("pii", "card_number", f"{who} a card number. It's masked in the record. Don't take card details on this line; send the secure payment link.")
        s.transcript.append({"turn": s.turn, "speaker": speaker, "text": stored, "t": t})

        clean = strip_fillers(stored)
        if speaker == "customer":
            self._customer(s, clean, emit)
        else:
            self._agent(s, clean, emit)
        return ev

    # ---------------------------------------------------------------- customer side
    def _customer(self, s: AssistState, text: str, emit):
        low = text.lower()
        new = self.intents.detect(text, s.intents)
        for k in new:
            s.intents.append(k)
            spec = self.pb["intents"][k]
            cards = [c for c in self.kb.search(text, [k]) if c["id"] not in s.shown_cards]
            s.shown_cards.update(c["id"] for c in cards)
            emit("intent", k, f"Customer need: {spec['label']}", cards=cards)
            for d in spec["disclosures"]:
                if d not in s.required:
                    s.required[d] = False
                    emit("checklist", d, self.pb["disclosures"][d]["label"])
        if not new and _QUESTION.search(text.strip()):
            cards = [c for c in self.kb.search(text, s.intents, k=1, min_score=3.0) if c["id"] not in s.shown_cards]
            for c in cards:
                s.shown_cards.add(c["id"])
                emit("card", c["id"], c["title"], cards=[c])

        for k, v in extract(text, s.today, s.asked).items():
            if s.fields.get(k) != v:
                s.fields[k] = v
                emit("field", k, f"{k.replace('_', ' ')}: {v}", value=v)

        for k, spec in self.pb["vulnerability"].items():
            if k not in s.flags and _matches(low, spec):
                s.flags.append(k)
                cards = []
                if k == "medical_equipment" or k == "age_or_health":
                    cards = [c for c in self.kb.search("priority services register", []) if c["id"] == "KB-107"]
                if k == "bereavement":
                    cards = [c for c in self.kb.search("bereavement condolences", []) if c["id"] == "KB-110"]
                s.shown_cards.update(c["id"] for c in cards)
                emit("vulnerability", k, f"{spec['label']}. {spec['tip']}", cards=cards)

        if s.complaint is None and _matches(low, self.pb["complaint"]):
            s.complaint = "open"
            cards = [c for c in self.kb.search("complaints process", []) if c["id"] == "KB-109"]
            emit("complaint", "log_complaint", "The customer is unhappy. " + self.pb["complaint"]["rule"], cards=cards)

        sent = self._sentiment(low)
        s.sentiment.append(sent)
        abusive = _has(low, self.pb["sentiment"]["abusive"])
        last3 = s.sentiment[-3:]
        falling = len(last3) == 3 and all(x < 0 for x in last3) and last3[-1] <= last3[0]
        if not s.escalated and (abusive or falling):
            s.escalated = True
            msg = ("Abusive language. Give one calm warning; if it continues, follow the abuse policy." if abusive else
                   "Frustration is rising. Acknowledge it, say exactly what you'll do next and by when, and avoid scripts.")
            emit("escalation", "abuse" if abusive else "falling_sentiment", msg)

    def _sentiment(self, low: str) -> float:
        words = re.findall(r"[a-z']+", low)
        joined = " ".join(words)
        neg = sum(1 for w in self.pb["sentiment"]["negative"] if re.search(rf"\b{re.escape(w)}\b", joined))
        pos = sum(1 for w in self.pb["sentiment"]["positive"] if re.search(rf"\b{re.escape(w)}\b", joined))
        neg += sum(1 for pat in self.pb["sentiment"].get("negative_patterns", []) if re.search(rf"\b{pat}\b", joined))
        return round((pos - neg) / max(1, pos + neg), 2) if pos + neg else 0.0

    # ---------------------------------------------------------------- agent side
    def _agent(self, s: AssistState, text: str, emit):
        for d, done in s.required.items():
            if not done and _matches(text, self.pb["disclosures"][d], "phrases"):
                s.required[d] = True
                emit("checklist_done", d, f"Done: {self.pb['disclosures'][d]['label']}")
        if s.complaint == "open" and _COMPLAINT_LOGGED.search(text):
            s.complaint = "logged"
            emit("complaint_logged", "log_complaint", "Complaint logged on the call.")
        low = text.lower()
        s.asked = ("account_number" if "account number" in low else "meter_reading" if re.search(r"\bmeter\b|\breading\b", low)
                   else "new_pin" if "pin code" in low else "affordable_amount" if "afford" in low else None)
        for k, v in extract(text, s.today).items():   # the agent often repeats identifiers back; prices it quotes are not fields
            if k in ("account_number", "meter_reading", "new_pin", "move_date") and k not in s.fields:
                s.fields[k] = v
                emit("field", k, f"{k.replace('_', ' ')}: {v}", value=v)
        if _CLOSING.search(text):
            missing = [d for d, done in s.required.items() if not done and d not in s.missing_warned]
            for d in missing:
                s.missing_warned.add(d)
                emit("missing", d, f"Before you close: {self.pb['disclosures'][d]['label']}")
            if s.complaint == "open" and "log_complaint" not in s.missing_warned:
                s.missing_warned.add("log_complaint")
                emit("missing", "log_complaint", "Before you close: log the complaint and give the reference number.")
