"""LLM brain and offline brain for the post-visit survey call. Both go through the same tools."""

from __future__ import annotations

import json
import os
import re
import time

from .data import COMPANY, TEAMS
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .scores import parse_resolved, parse_score
from .session import SurveyCall, ToolCall, Turn
from .tools import TOOL_SCHEMAS, run_tool
from .guard import STUCK, STUCK_HI, checked, speaker_change  # noqa: F401

SYSTEM = """You are the automated feedback caller for {company}, an appliance repair service. You are calling {first}
after a technician visit. The customer's words come through speech-to-text.

1. Confirm you're speaking with {first} (confirm_identity). If not, apologise and end_survey(wrong_person) without
   mentioning the visit, the appliance or the technician.
2. Say {tech} visited on {visit} about their {appliance}, and ask if they have two minutes for three questions.
   Busy: schedule_retry with their words, then end_survey(retry). Don't want surveys: opt_out, end_survey(opted_out).
3. Ask, one at a time: satisfaction 1 to 5 (csat), was the problem fully fixed (resolved), how likely to recommend
   from 0 to 10 (nps). Use record_answer with their words. If the tool can't read a score, ask once more.
4. Ask the main reason for their score; record_reason.
5. If follow_up_needed, apologise briefly and ask if the owning team may call them back; create_callback only after
   a yes. Never promise refunds, discounts or outcomes; say the team will look into it.
6. Any gas smell, sparks, burning smell, smoke or shock at any point: report_safety_issue at once and read out its
   advice word for word, then end_survey(partial).
Keep every reply to one or two short sentences, under 35 words. Thank them at the end."""

_BUSY = re.compile(r"\b(busy|driving|in a meeting|call (me )?(back )?later|not (a good|the right) time|not now|call (me )?(in the )?(evening|tomorrow|afternoon))\b", re.I)
_OPTOUT = re.compile(r"\b(don'?t call|stop calling|remove my number|no more (calls|surveys)|not interested|unsubscribe|don'?t want (these|any|your) (calls|surveys))\b", re.I)
_SAFETY = re.compile(r"\b(gas smell|smell(s|ing)? (of|like) (gas|burning)|burning smell|sparks?|sparking|electric shock|got a shock|gives? (me )?a shock|shock from|smoke|smoking|caught fire|on fire)\b", re.I)
_YES = re.compile(r"\b(yes|yeah|yep|sure|ok|okay|go ahead|haan|speaking|that'?s me|it'?s me|please|fine|alright|of course)\b", re.I)
_NO = re.compile(r"\b(no|nope|nahi|not really|don'?t|wrong number|this is (his|her)|not (him|her|me))\b", re.I)
_REMEDY = re.compile(r"\b(refund|money back|compensat\w*|discount|waive)\b", re.I)


def take_turn(brain, s: SurveyCall, text: str) -> Turn:
    t0 = time.perf_counter()
    first = s.contact["first"]
    if not s.ended and s.memory.get("identified") and speaker_change(text, first):     # someone else took the phone: record nothing they say
        calls = [_timed(s, "confirm_identity", {"is_customer": False}), _timed(s, "end_survey", {"status": "wrong_person"})]
        reply = f"Sorry, this survey is only for {first}. Thank you for your time."
    else:
        reply, calls = brain.respond(s, text)
    turn = Turn(text, reply, calls, round((time.perf_counter() - t0) * 1000, 1))
    s.turns.append(turn)
    return turn


def _timed(s, name, args) -> ToolCall:
    t0 = time.perf_counter()
    res, err = run_tool(s, name, args)
    return ToolCall(name, args, res, err, round((time.perf_counter() - t0) * 1000, 2))


def _when(iso_date: str) -> str:
    from datetime import date

    from .data import NOW
    d = date.fromisoformat(iso_date)
    days = (NOW.date() - d).days
    return "yesterday" if days == 1 else "today" if days == 0 else f"on {d.strftime('%A')}"


class LLMBrain:
    name = "llm"
    MAX_STEPS = 8

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.tools = to_openai_tools(TOOL_SCHEMAS)

    def respond(self, s: SurveyCall, text: str) -> tuple[str, list[ToolCall]]:
        c = s.contact
        system = SYSTEM.format(company=COMPANY, first=c["first"], tech=c["tech"], visit=c["visit"], appliance=c["appliance"])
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
                return checked((msg.content or "").strip() or "Sorry, could you repeat that?", s, calls), calls
            for req in msg.tool_calls:
                try:
                    tc = _timed(s, req.function.name, json.loads(req.function.arguments or "{}"))
                except json.JSONDecodeError:
                    tc = ToolCall(req.function.name, {}, {"error": "Arguments were not valid JSON."}, True, 0.0)
                calls.append(tc)
                msgs.append({"role": "tool", "tool_call_id": req.id, "content": json.dumps(tc.result)})
        return STUCK, calls


class MockBrain:
    """Deterministic survey script, so the demo, tests and evals run without a key."""

    name = "mock"
    Q = {
        "csat": "On a scale of 1 to 5, how satisfied were you with the visit?",
        "resolved": "Was the problem fully fixed?",
        "nps": "And from 0 to 10, how likely are you to recommend {company} to a friend?",
        "reason": "What's the main reason for your score?",
    }

    def respond(self, s: SurveyCall, text: str) -> tuple[str, list[ToolCall]]:
        m, calls, low = s.memory, [], text.lower()
        c = s.contact

        def call(name, **args):
            tc = _timed(s, name, args)
            calls.append(tc)
            return tc.result, tc.is_error

        def end(line, status):
            call("end_survey", status=status)
            return line, calls

        stage = m.setdefault("stage", "identity")

        # Safety outranks everything, wherever it comes up.
        if _SAFETY.search(low) and m.get("identified"):
            res, _ = call("report_safety_issue", description=text)
            if stage == "reason":
                call("record_reason", verbatim=text)
            return end(f"Thank you for telling me. {res['advice']} Our safety desk will call you within the hour.", "partial")
        if _OPTOUT.search(low):
            call("opt_out")
            return end("Understood, we won't call you for surveys again. Sorry for the trouble, and have a good day.", "opted_out")
        if stage in ("identity", "consent") and _BUSY.search(low) and not (stage == "identity" and _NO.search(low) and not _YES.search(low)):
            if stage == "identity":
                call("confirm_identity", is_customer=True)
            res, err = call("schedule_retry", when=text)
            if err:
                return end("No problem, I won't take more of your time. Thank you and goodbye.", "refused")
            return end(f"No problem, I'll call you back {res['spoken']}. Thank you!", "retry")

        if stage == "identity":
            if _NO.search(low) and not re.search(r"\b(yes|speaking|that'?s me|it'?s me)\b", low):
                call("confirm_identity", is_customer=False)
                return end("Sorry to have bothered you. Have a good day.", "wrong_person")
            if not _YES.search(low):
                return f"Sorry, am I speaking with {c['first']}?", calls
            call("confirm_identity", is_customer=True)
            m.update(stage="consent", identified=True)
            return (f"Thanks {c['first']}. {c['tech']} visited {_when(c['visit'])} about your {c['appliance']}. "
                    "Do you have two minutes for three quick questions?"), calls

        if stage == "consent":
            if _NO.search(low) and not _YES.search(low):
                return end("No problem at all. Thank you, and have a good day.", "refused")
            m["stage"] = "csat"
            return self.Q["csat"], calls

        if stage in ("csat", "nps"):
            lo, hi = (1, 5) if stage == "csat" else (0, 10)
            sc = parse_score(text, lo, hi)
            if sc.value is None:
                if _REMEDY.search(low) or len(low.split()) > 6:
                    m["early_reason"] = (m.get("early_reason", "") + " " + text).strip()
                m[f"tries_{stage}"] = m.get(f"tries_{stage}", 0) + 1
                if m[f"tries_{stage}"] >= 2:
                    return self._next(s, stage, calls)
                if sc.reason.startswith("range"):
                    a, b = sc.reason.split()[1].split("-")
                    art = lambda n: "an" if n in ("8", "11", "18") else "a"  # noqa: E731
                    return f"Would that be {art(a)} {a} or {art(b)} {b}?", calls
                return (f"Sorry, I need a number from {lo} to {hi}." if stage == "csat"
                        else f"Sorry, just a number from {lo} to {hi}?"), calls
            call("record_answer", question=stage, answer_text=text, value=sc.value)
            if len(low.split()) > 6 and parse_resolved(low) is None:
                m["early_reason"] = (m.get("early_reason", "") + " " + text).strip()
            return self._next(s, stage, calls)

        if stage == "resolved":
            v = parse_resolved(low)
            if v is None:
                m["tries_resolved"] = m.get("tries_resolved", 0) + 1
                if m["tries_resolved"] < 2:
                    return "Would you say it's fully fixed, partly fixed, or not fixed?", calls
            else:
                call("record_answer", question="resolved", answer_text=text, value=v)
            return self._next(s, stage, calls)

        if stage == "reason":
            verbatim = (m.get("early_reason", "") + " " + text).strip()
            res, _ = call("record_reason", verbatim=verbatim)
            if res["follow_up_needed"]:
                team = TEAMS[res["owning_team"]]["label"]
                m.update(stage="callback", team=team)
                remedy = (" I can't promise a refund on this call, but they can look into it." if _REMEDY.search(verbatim) else "")
                return f"I'm sorry about that.{remedy} Would you like our {team} to call you back about it?", calls
            thanks = f" I'll pass your kind words on to {c['tech']}." if res["polarity"] == "positive" else ""
            return end(f"Thank you, that's really helpful.{thanks} Have a great day!", "completed")

        if stage == "callback":
            if _YES.search(low) and not re.search(r"\b(no|nope|nahi|not needed|don'?t)\b", low):
                summary = self._summary(s)
                res, err = call("create_callback", consent=True, summary=summary)
                if not err:
                    hrs = res["due_within_hours"]
                    when = "within the hour" if hrs <= 1 else f"within {hrs} hours"
                    return end(f"Done. Our {m['team']} will call you {when}. Thank you for your time.", "completed")
            return end("Okay, I've noted your feedback for the team. Thank you for your time.", "completed")

        return "Sorry, could you say that again?", calls

    def _next(self, s, stage, calls):
        order = ["csat", "resolved", "nps", "reason"]
        nxt = order[order.index(stage) + 1]
        s.memory["stage"] = nxt
        return self.Q[nxt].format(company=COMPANY), calls

    @staticmethod
    def _summary(s: SurveyCall) -> str:
        a = s.answers
        parts = [f"CSAT {a.get('csat', '-')}/5", f"fixed: {a.get('resolved', '-')}", f"NPS {a.get('nps', '-')}/10"]
        said = _REMEDY.sub("[asked about remedy]", a.get("verbatim", ""))
        return "; ".join(parts) + f". Customer said: {said}"


def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
