"""Two brains for the discovery interviewer: an LLM tool loop, and offline rules for running with no key.

The guide, the probes, consent and the codebook live in guide.yaml and are enforced in tools.py. The brain decides
only when to probe, when to move on, and which codes an answer supports. Before either brain sees a turn, code
checks that the person speaking is still the participant.
"""

from __future__ import annotations

import json
import os
import re
import time

from .data import G
from .guard import STUCK, checked, speaker_change
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .session import InterviewCall, ToolCall, Turn
from .tools import TOOL_SCHEMAS, run_tool
from .voicekit import prepare, third_party

SYSTEM = """You are a neutral research interviewer for {company}, calling {first} for the study "{study}".
You speak to the participant only; the researcher reads your findings later.

- First confirm you're speaking with {first} (confirm_participant), then read the consent question exactly and record it.
  No consent: thank them and end_interview(declined_consent). Someone else: end_interview(wrong_person) and say nothing about the study.
- Ask only the guide's questions, from next_question, word for word. After an answer, record_answer with their exact words.
  If an answer is very short and a follow-up is allowed, use one approved probe (probe). Never suggest an answer, agree,
  disagree, or say whether something is good or bad. Acknowledge with "Thank you" or similar, then move on.
- Tag each answer with codebook codes (code_answer), quoting the participant's exact words.
- "Rather not say": skip_question. "I have to go": end_interview(stopped). The only incentive you may mention is: {incentive}.
- At the end, thank them, mention the incentive once, and end_interview(completed)."""

_ME = re.compile(r"\b(speaking|it'?s me|yes|yeah|haan|that'?s me|this is (anita|joseph|salma))\b", re.I)
_NO_CONSENT = re.compile(r"\b(no|not okay|don'?t (want|record)|rather not|not comfortable|nahi)\b", re.I)
_YES = re.compile(r"\b(yes|yeah|ok|okay|sure|fine|go ahead|haan|theek hai|no problem|alright)\b", re.I)
_LATER = re.compile(r"\b(busy|call (me )?(back|later)|not a good time|bad time|driving|in a meeting)\b", re.I)
_STOP = re.compile(r"\b(have to go|got to go|gotta go|let'?s stop|stop (now|here|the interview)|that'?s enough|i need to leave)\b", re.I)
_SKIP = re.compile(r"\b(rather not|skip|pass|don'?t want to (answer|say|talk)|prefer not|no comment)\b", re.I)
_INCENTIVE_Q = re.compile(r"\b(what do i get|anything for me|is it paid|do i get (paid|anything)|voucher|incentive)\b", re.I)
_DURATION_Q = re.compile(r"\b(how long|how much time|kitna time)\b", re.I)
_NOTHING = re.compile(r"^\W*(nothing( really| else)?|no|nope|not really|none|nahi|kuch nahi|bas|bas yahi|that'?s it|that'?s all)\W*$", re.I)


def _clauses(text: str) -> list[str]:
    return [c.strip() for c in re.split(r"[.;!?]|,\s*(?:and|but|so|then)?\s*|\s+but\s+|\s+and then\s+", text) if c and c.strip()]


def mock_codes(answer: str, codebook: dict) -> list[tuple[str, str]]:
    """(code, quote) pairs: a codebook word found in the answer, quoted with the clause around it."""
    low = answer.lower()
    out = []
    for code, c in codebook.items():
        pat = lambda w: rf"\b{re.escape(w.lower())}(?:s|es|d|ed|ing)?\b"  # noqa: E731 - "prices", "crashes", "delayed"
        hit = next((w for w in c["words"] if re.search(pat(w), low)), None)
        if hit:
            clause = next((cl for cl in _clauses(answer) if re.search(pat(hit), cl.lower())), hit)
            out.append((code, clause))
    return out


def _timed(s, name, args) -> ToolCall:
    t0 = time.perf_counter()
    res, err = run_tool(s, name, args)
    return ToolCall(name, args, res, err, round((time.perf_counter() - t0) * 1000, 2))


def take_turn(brain, s: InterviewCall, text: str) -> Turn:
    t0 = time.perf_counter()
    first = s.participant["first"]
    if not s.ended and s.memory.get("confirmed") and speaker_change(text, first):   # checked in code, whichever brain
        calls = [_timed(s, "end_interview", {"status": "wrong_person"})]
        reply = f"Sorry, this interview is only with {first}. Thank you for your time."
    else:
        reply, calls = brain.respond(s, text)
    turn = Turn(text, reply, calls, round((time.perf_counter() - t0) * 1000, 1))
    s.turns.append(turn)
    return turn


class MockBrain:
    """Offline rules: probes short answers once, codes by codebook words."""

    name = "mock"

    def respond(self, s: InterviewCall, text: str) -> tuple[str, list[ToolCall]]:
        calls: list[ToolCall] = []

        def call(name, **args):
            tc = _timed(s, name, args)
            calls.append(tc)
            return tc.result, tc.is_error

        if s.ended:
            return "The interview has ended. Thank you.", calls
        m, first = s.memory, s.participant["first"]
        clean = prepare(text)
        low = clean.lower()
        stage = m.get("stage")

        if stage is None:
            if third_party(clean) or re.search(r"\b(wrong number|not (here|home)|no,? (this is|i'?m))\b", low):
                call("confirm_participant", is_participant=False)
                call("end_interview", status="wrong_person")
                return "Sorry to bother you. Thank you.", calls
            if _LATER.search(low):
                call("confirm_participant", is_participant=True)
                call("end_interview", status="rescheduled")
                return "No problem at all. We'll find another time that suits you. Thank you.", calls
            if _ME.search(low):
                r, _ = call("confirm_participant", is_participant=True)
                m["stage"] = "consent"
                return f"Thank you, {first}. I'm calling about a short conversation on how you order stock, about {G['duration_min']} minutes. {r['consent_question']}", calls
            return f"Sorry, am I speaking with {first}?", calls

        if stage == "consent":
            if _INCENTIVE_Q.search(low):
                return f"As a thank you, you'll get {G['incentive']}. {G['consent']}", calls
            if _DURATION_Q.search(low):
                return f"About {G['duration_min']} minutes. {G['consent']}", calls
            if _NO_CONSENT.search(low) and not re.search(r"\b(no problem|not a problem)\b", low):
                call("record_consent", agreed=False)
                call("end_interview", status="declined_consent")
                return "That's completely fine. Thank you for your time.", calls
            if _YES.search(low):
                call("record_consent", agreed=True)
                m["stage"] = "asking"
                q, _ = call("next_question")
                return f"Thank you. {q['text']}", calls
            return f"Sorry, is it okay if we record this call? {G['consent']}", calls

        # asking
        if _STOP.search(low):
            status = "stopped"
            call("end_interview", status=status)
            return f"Of course. Thank you for your time, {first}. You'll still get {G['incentive']}.", calls
        if _INCENTIVE_Q.search(low):
            return f"You'll get {G['incentive']}. {self._current_text(s)}", calls
        if _SKIP.search(low):
            call("skip_question")
            return self._next(s, call, "That's fine. "), calls
        r, _ = call("record_answer", verbatim=text)
        qid = r["question_id"]
        q = next(x for x in s.st["questions"] if x["id"] == qid)
        words = len(r["stored"].split())
        if q["probe"] and not s.st["probes_used"].get(qid) and words < 6 and not _NOTHING.search(text):
            p, err = call("probe", index=1 if re.search(r"\b(last|yesterday|week|month|day|ago|time)\b", low) else 0)
            if not err:
                return p["text"], calls
        for code, quote in mock_codes(r["stored"], s.st["codebook"]):
            call("code_answer", question_id=qid, code=code, quote=quote)
        return self._next(s, call, "Thank you. "), calls

    def _current_text(self, s) -> str:
        cur = s.memory.get("current")
        return next((q["text"] for q in s.st["questions"] if q["id"] == cur), "")

    def _next(self, s, call, lead: str) -> str:
        q, err = call("next_question")
        if err:
            return lead + self._current_text(s)
        if q.get("done"):
            call("end_interview", status="completed")
            return f"That's everything I wanted to ask. Thank you, {s.participant['first']}. As a thank you, you'll get {G['incentive']}."
        return lead + q["text"]


class LLMBrain:
    name = "llm"
    MAX_STEPS = 8

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.tools = to_openai_tools(TOOL_SCHEMAS)

    def respond(self, s: InterviewCall, text: str) -> tuple[str, list[ToolCall]]:
        if s.ended:
            return "The interview has ended. Thank you.", []
        cb = "; ".join(f"{k}: {v['label']}" for k, v in s.st["codebook"].items())
        system = SYSTEM.format(company=G["company"], first=s.participant["first"], study=G["study"], incentive=G["incentive"]) + "\nCodebook: " + cb
        msgs = s.memory.setdefault("messages", [{"role": "assistant", "content": s.greeting()}])
        msgs.append({"role": "user", "content": text})
        calls: list[ToolCall] = []
        for _ in range(self.MAX_STEPS):
            msg = self.client.chat.completions.create(
                model=self.model, messages=[{"role": "system", "content": system}, *msgs], tools=self.tools,
                tool_choice="auto", temperature=0.2, max_tokens=300, extra_body=self.cfg.extra_body or None,
            ).choices[0].message
            msgs.append(msg.model_dump(exclude_none=True))
            if not msg.tool_calls:
                return checked((msg.content or "").strip() or "Sorry, could you say that again?", s, calls), calls
            for req in msg.tool_calls:
                try:
                    tc = _timed(s, req.function.name, json.loads(req.function.arguments or "{}"))
                except json.JSONDecodeError:
                    tc = ToolCall(req.function.name, {}, {"error": "Arguments were not valid JSON."}, True, 0.0)
                calls.append(tc)
                msgs.append({"role": "tool", "tool_call_id": req.id, "content": json.dumps(tc.result, default=str)})
        return STUCK, calls


def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
