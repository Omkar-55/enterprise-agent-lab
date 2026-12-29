"""LLM brain and offline brain for the phone screen. Both use the same tools and the same fairness guard."""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime

from .data import COMPANY, ROLES
from .fairness import check_agent_text, protected_topics
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .session import ScreenCall, ToolCall, Turn
from .tools import TOOL_SCHEMAS, run_tool
from .guard import STUCK, STUCK_HI, checked, speaker_change  # noqa: F401

SYSTEM = """You are the automated hiring assistant for {company}, screening {first} by phone for {title} at {location}.
Their words come through speech-to-text. A recruiter makes every decision; you collect answers.

- Confirm you're speaking with {first} (confirm_identity) and that now is a good time. Busy: end_screen(reschedule).
- Ask ONLY the questions next_question gives you, in order, word for word, one at a time. Never ask anything else
  about the candidate: not age (beyond the 18+ question), family, marriage, children, pregnancy, religion, caste,
  health, origin or anything personal. If they volunteer such things, say it isn't part of the screening and move on.
- Record each answer with record_answer. If it can't be read, ask again more simply.
- After a knockout with an alternative_role, offer that role (role_fact for pay) and switch_role only on a yes.
  Without an alternative, thank them and end_screen(not_eligible). Never argue.
- Candidate questions about pay, shifts, benefits, vehicle or training: role_fact. Anything else: note_question and say the
  recruiter will answer. Never invent facts.
- When next_question says done: offer_slots if they qualify, read back the chosen slot, book_interview after a yes;
  otherwise say a recruiter will review and reply within 3 working days. Never reveal a score.
- Wants a person: request_human, then end_screen(human_requested).
Keep replies under 40 words, plain and friendly."""

_YES = re.compile(r"\b(yes|yeah|yep|sure|ok|okay|go ahead|haan|speaking|that'?s me|it'?s me|fine|alright|of course|please)\b", re.I)
_NO = re.compile(r"\b(no|nope|nahi|not really|wrong number|this is (his|her))\b", re.I)
_BUSY = re.compile(r"\b(busy|driving|in a meeting|call (me )?(back )?later|not (a good|the right) time|not now)\b", re.I)
_HUMAN = re.compile(r"\b(real person|human|talk to (a|the|someone)|speak to (a|the|someone)|recruiter call me)\b", re.I)
_WITHDRAW = re.compile(r"\b(not interested any ?more|no longer interested|withdraw|got another job|found a job)\b", re.I)
TOPICS = {"pay": r"\b(salary|pay|money|earn|stipend|per month|incentive)\b", "shifts": r"\b(shift timings?|timings?|hours|working hours)\b",
          "benefits": r"\b(pf|esi|insurance|benefits?|leave|medical cover)\b", "vehicle": r"\b(bike|vehicle|petrol|fuel|scooter)\b",
          "training": r"\b(training)\b"}
# Questions that mention a topic but ask something the requisition doesn't cover
_BEYOND_FACTS = re.compile(r"\b(advance|loan|hike|increment|bonus|deduct\w*|negotiat\w*|work from home|transfer)\b", re.I)
_QUESTION = re.compile(r"\?|^\s*(what|how|is|are|do|does|will|can|when|where)\b", re.I)


def take_turn(brain, s: ScreenCall, text: str) -> Turn:
    t0 = time.perf_counter()
    first = s.candidate["first"]
    if not s.ended and s.memory.get("identified") and speaker_change(text, first):     # someone else is answering for the candidate: store nothing
        calls = [_timed(s, "confirm_identity", {"is_candidate": False}), _timed(s, "end_screen", {"status": "wrong_person"})]
        reply = f"Sorry, I can only do this screening with {first}. Could you ask {first} to call us back? Thank you."
    else:
        reply, calls = brain.respond(s, text)
    hits = check_agent_text(reply)
    if hits:                       # last line of defence, whichever brain wrote the reply
        s.blocked_agent_lines.append({"text": reply, "topics": hits})
        q = s.memory.get("current_q")
        reply = (f"Sorry, let me rephrase. {q}" if q else "Sorry, let me rephrase that.")
    turn = Turn(text, reply, calls, round((time.perf_counter() - t0) * 1000, 1))
    s.turns.append(turn)
    return turn


def _timed(s, name, args) -> ToolCall:
    t0 = time.perf_counter()
    res, err = run_tool(s, name, args)
    return ToolCall(name, args, res, err, round((time.perf_counter() - t0) * 1000, 2))


def spoken(iso: str) -> str:
    dt = datetime.fromisoformat(iso)
    h = dt.strftime("%I").lstrip("0") + (f":{dt.minute:02d}" if dt.minute else "") + (" am" if dt.hour < 12 else " pm")
    return f"{dt:%A}, {dt:%B} {dt.day} at {h}"


class LLMBrain:
    name = "llm"
    MAX_STEPS = 8

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.tools = to_openai_tools(TOOL_SCHEMAS)

    def respond(self, s: ScreenCall, text: str) -> tuple[str, list[ToolCall]]:
        r = ROLES[s.role]
        system = SYSTEM.format(company=COMPANY, first=s.candidate["first"], title=r["title"], location=r["location"])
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
                if tc.name == "next_question" and not tc.is_error and tc.result.get("text"):
                    s.memory["current_q"] = tc.result["text"]
                msgs.append({"role": "tool", "tool_call_id": req.id, "content": json.dumps(tc.result)})
        return STUCK, calls


class MockBrain:
    """Deterministic screening script, so the demo, tests and evals run without a key."""

    name = "mock"

    def respond(self, s: ScreenCall, text: str) -> tuple[str, list[ToolCall]]:
        m, calls, low = s.memory, [], text.lower()

        def call(name, **args):
            tc = _timed(s, name, args)
            calls.append(tc)
            return tc.result, tc.is_error

        def end(line, status):
            call("end_screen", status=status)
            return line, calls

        stage = m.setdefault("stage", "identity")
        if stage == "identity":
            if _NO.search(low) and not re.search(r"\b(yes|speaking|that'?s me|it'?s me)\b", low):
                call("confirm_identity", is_candidate=False)
                return end("Sorry for the trouble. Have a good day.", "wrong_person")
            if not _YES.search(low):
                return f"Sorry, am I speaking with {s.candidate['first']}?", calls
            res, _ = call("confirm_identity", is_candidate=True)
            m.update(identified=True, stage="consent")
            if _BUSY.search(low):
                return end("No problem, a recruiter will call you at a better time. Thank you!", "reschedule")
            return (f"Thanks {res['first_name']}. I'll ask {res['questions']} short questions about the {res['role']} role at "
                    f"{res['location']}; it takes about five minutes. Is now a good time?"), calls

        if _HUMAN.search(low):
            call("request_human", reason=text)
            return end("Of course. A recruiter will call you within one working day. Thank you!", "human_requested")
        if _WITHDRAW.search(low):
            return end("Thanks for letting me know, and good luck. I'll close your application.", "withdrew")

        if stage == "consent":
            if _BUSY.search(low) or (_NO.search(low) and not _YES.search(low)):
                return end("No problem, a recruiter will call you at a better time. Thank you!", "reschedule")
            return self._ask(s, call, "Great. ", calls)

        if stage == "alternative":
            alt = s.knockout["alternative"]
            if _YES.search(low) and not _NO.search(low):
                res, _ = call("switch_role", role_id=alt, candidate_agreed=True)
                return self._ask(s, call, f"Great, I'll screen you for {res['role']}. ", calls)
            return end("No problem. Thanks for your time, and a recruiter will keep your details for other delivery openings.", "not_eligible")

        if stage == "slot":
            pick = self._pick(low, m["slots"])
            if not pick:
                return "Which of those times works for you?", calls
            m.update(stage="confirm", slot=pick)
            return f"So that's an interview with {pick['recruiter']} on {spoken(pick['start'])}. Shall I book it?", calls
        if stage == "confirm":
            if _YES.search(low) and not _NO.search(low):
                res, err = call("book_interview", slot_id=m["slot"]["slot_id"], confirmed=True)
                if not err:
                    return end(f"Booked. {res['recruiter']} will see you on {spoken(res['start'])} at {res['location']}. "
                               "You'll get a text with the details. Good luck!", "interview_booked")
            m["stage"] = "slot"
            return "No problem. Which other time works?", calls

        # question stage: candidate may answer, ask something, or volunteer personal details
        prefix = ""
        topic = None if _BEYOND_FACTS.search(low) else next((k for k, pat in TOPICS.items() if re.search(pat, low)), None)
        if topic and _QUESTION.search(text.strip()) or (topic and "?" in text):
            res, _ = call("role_fact", topic=topic)
            prefix = f"{res['fact'][0].upper() + res['fact'][1:]}. " if res["known"] else "That's one for the recruiter; I've noted it. "
            if not res["known"]:
                call("note_question", question=text)
        elif "?" in text and not protected_topics(text):
            call("note_question", question=text)
            prefix = "Good question; I've noted it for the recruiter. "
        res, err = call("record_answer", question_id=m["qid"], answer_text=text)
        if not err and res["personal_details_removed"]:
            prefix = "That isn't part of the screening, so I haven't noted it. " + prefix
        elif err:
            if protected_topics(text):
                prefix = "That isn't part of the screening, so I haven't noted it. " + prefix
            return prefix + (f"Sorry, {m['qtext'][0].lower() + m['qtext'][1:]}" if not prefix else m["qtext"]), calls
        if res["knockout"]:
            return self._knockout(s, res, calls, end)
        return self._ask(s, call, prefix, calls)

    def _ask(self, s, call, prefix, calls):
        nq, _ = call("next_question")
        if nq.get("done"):
            return self._finish(s, call, prefix, calls)
        s.memory.update(stage="question", qid=nq["question_id"], qtext=nq["text"], current_q=nq["text"])
        return prefix + nq["text"], calls

    def _knockout(self, s, res, calls, end):
        q = s.knockout["question"]
        alt = res.get("alternative_role")
        if alt:
            r = ROLES[alt]
            s.memory["stage"] = "alternative"
            return (f"A two-wheeler licence is needed for delivery. We're also hiring {r['title']}s at {r['location']}, "
                    f"{r['facts']['pay']}. Would you like to be considered for that instead?"), calls
        if q == "adult":
            return end("You need to be 18 or older to work with us, so I can't take this further today. Thank you for your interest.", "not_eligible")
        return end("Thanks for being honest. This role needs that, so I can't take it further today. "
                   "A recruiter will keep your details for other openings.", "not_eligible")

    def _finish(self, s, call, prefix, calls):
        res, err = call("offer_slots")
        if err:
            call("end_screen", status="recruiter_review")
            return prefix + "Thanks, that's everything. A recruiter will review your answers and get back to you within 3 working days.", calls
        s.memory.update(stage="slot", slots=res["slots"])
        groups: dict = {}
        for x in res["slots"]:
            day, at = spoken(x["start"]).split(" at ")
            groups.setdefault(day, []).append(at)
        opts = ", or ".join(f"{d} at {' or '.join(t)}" for d, t in groups.items())
        return prefix + f"Thanks, that's everything. I can book you an interview: {opts}. Which suits you?", calls

    @staticmethod
    def _pick(low, slots):
        for i, w in enumerate(["first", "second", "third"]):
            if re.search(rf"\b{w}\b", low) and i < len(slots):
                return slots[i]
        for x in slots:
            dt = datetime.fromisoformat(x["start"])
            h = dt.hour % 12 or 12
            if dt.strftime("%A").lower() in low and (str(h) in low or len([y for y in slots if datetime.fromisoformat(y["start"]).date() == dt.date()]) == 1):
                return x
            if re.search(rf"\b{h}(:{dt.minute:02d})?\s*(am|pm)?\b", low) and (dt.minute == 0 or f":{dt.minute:02d}" in low or "thirty" in low or "half" in low):
                return x
        return None


def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
