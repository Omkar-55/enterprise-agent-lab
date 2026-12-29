"""Two brains for the sales call logger: an LLM tool loop, and offline rules for running with no key.

The rep talks through a meeting; the brain stages CRM changes with the rep's words, asks for what a stage still needs,
reads the changes back and saves on a yes. What may be changed, and what each value must match, is in tools.py.
"""

from __future__ import annotations

import json
import os
import re
import time

from .data import CRM, TODAY
from .guard import STUCK, checked
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .parse import parse_day, parse_inr, say_day, say_inr
from .session import DebriefCall, ToolCall, Turn
from .tools import TOOL_SCHEMAS, run_tool

SYSTEM = """You turn a sales rep's spoken debrief into a CRM update for {company}. The rep is {rep}, already signed in.

- Find the account (find_account). Only the rep's own accounts can be changed.
- Stage each change with propose_change, quoting the rep's exact words. Amounts in rupees as a number (12 lakh is
  1200000), dates as YYYY-MM-DD (today is {today}). Never fill in a value the rep didn't say: ask instead.
- If a stage is staged, check_stage and ask for anything it still needs, one question at a time.
- Before saving, get_changes and read every change back briefly, then ask "Shall I save that?". Save only on a yes,
  and only if nothing changed after the read-back. A correction means stage it again and read back again.
- Keep replies short: the rep is probably walking to the car."""

_ACC_WORD = re.compile(r"\b(north\s?wind|bluefin|blue fin|sunrise|north\s?star|north)\b", re.I)
_YES = re.compile(r"^\W*(yes|yeah|yep|yup|sure|ok(ay)?|go ahead|save( it)?|correct|perfect|haan|that'?s right|looks good|do it)\b", re.I)
_NO_SAVE = re.compile(r"\b(don'?t save|cancel|forget it|scrap (it|that)|discard|never ?mind)\b", re.I)
_NOTHING = re.compile(r"\b(nothing (changed|new|to update)|no update|just a check.?in)\b", re.I)
STAGE_WORDS = [
    ("closed_won", r"\b(signed|we won|closed (it|the deal)|got the (po|purchase order)|po (is|number)|purchase order)\b"),
    ("closed_lost", r"\b(we lost|lost (it|the deal)|went with|(chose|picked|selected) (zentrix|oakline|fleetora|another|someone)|awarded (it )?to|is gone|dropped (us|the project)|not going ahead)\b"),
    ("negotiation", r"\b(negotiat\w*|discount|haggl\w*|pushing back on (the )?price|commercials?)\b"),
    ("proposal", r"\b(want(s|ed)? a (proposal|quote)|asked for a (proposal|quote)|send(ing)? (them |a |the )?(proposal|quote)|proposal)\b"),
    ("demo", r"\b(book(ed)? a demo|want(s|ed)? a demo|demo (next|on))\b"),
]
_CLOSE = re.compile(r"\b(close|closing|sign|signing|decide|decision|go.?live|budget approval)\b.{0,25}\b(by|on|before|end of|in)\b", re.I)
_NEXT = re.compile(r"\b(next (step|call|meeting|visit)|i[’']ll|i will|we[’']ll|we will|i[’']m going to|we[’']re going to|plan to|follow(ing)? up|send(ing)? (them|the)|"
                   r"meet(ing)? again|call (them|him|her) back|they[’']ll)\b", re.I)    # "we'll" needs its apostrophe, or "well" matches
_DM = re.compile(r"\b(?:decision maker is|decision-maker is|signs off is|final say is)\s+([A-Z][\w.]*(?: [A-Z][\w.]*){0,3})|"
                 r"\b((?:Dr|Mr|Ms|Mrs)\.? [A-Z]\w+(?: [A-Z]\w+)?|[A-Z]\w+ [A-Z]\w+)(?: is the decision maker| signs off| has the final say| makes the call)")   # no re.I: names start with capitals
_PO = re.compile(r"\b(?:po|purchase order)(?: number)?(?: is)?\s*(?:no\.?\s*)?(?:po-?)?(\d{4,8})\b", re.I)
_LOSS = re.compile(r"\b(?:because|since|as)\s+(.{4,80}?)(?:[.!?]|$)|\b(went with (?:zentrix|oakline|fleetora)[^.,!?]{0,60})", re.I)


# A value said with a hedge is asked about, not written: "could be 12 or maybe 14 lakh", "might sign next month",
# "I think they might be talking to Fleetora". A wrong value in the CRM costs more than a blank one.
_HEDGE = re.compile(r"\b(could be|maybe|might|not sure|probably|or so|i think|depending on|tentative\w*|perhaps|possibly|"
                    r"somewhere around|\d+(\.\d+)?\s*(lakh\w*)?\s*(or|to)\s*(maybe\s*)?\d+)\b", re.I)
_BLANK = re.compile(r"\b(leave (it|that|the \w+( \w+)?) (blank|empty|open|out)|leave it|blank|skip (it|that)|don'?t (put|add|note) (it|that|anything)|"
                    r"remove (it|that|the \w+)|no,? leave)\b", re.I)
FIELD_WORDS = [("amount_inr", r"\b(value|amount|price|deal size|number)\b"), ("competitor", r"\bcompetitor|zentrix|oakline|fleetora\b"),
               ("close_date", r"\bclose|closing|sign\w*\b"), ("next_step", r"\bnext step\b")]
ASK_UNSURE = {"amount_inr": "What should I put down for the deal value, or shall I leave it blank?",
              "competitor": "Should I note {c} as a competitor, or leave it blank?",
              "close_date": "Should I put a close date, or leave it blank?"}


def _timed(s, name, args) -> ToolCall:
    t0 = time.perf_counter()
    res, err = run_tool(s, name, args)
    return ToolCall(name, args, res, err, round((time.perf_counter() - t0) * 1000, 2))


def _clauses(text: str) -> list[str]:
    return [c.strip() for c in re.split(r"(?<!\d)\.|\.(?!\d)|[;!?]|,\s+(?=and |but |so |then )|\s+and then\s+|\s+but\s+", text) if c.strip()]   # "9.5 lakh" stays whole


def take_turn(brain, s: DebriefCall, text: str) -> Turn:
    t0 = time.perf_counter()
    s.memory["hearing"] = text
    reply, calls = brain.respond(s, text)
    s.memory["hearing"] = ""
    turn = Turn(text, reply, calls, round((time.perf_counter() - t0) * 1000, 1))
    s.turns.append(turn)
    return turn


class MockBrain:
    """Offline rules: pull CRM fields out of the rep's words, ask for what a stage needs, read back, save on a yes."""

    name = "mock"

    def respond(self, s: DebriefCall, text: str) -> tuple[str, list[ToolCall]]:
        calls: list[ToolCall] = []

        def call(tool, **args):
            tc = _timed(s, tool, args)
            calls.append(tc)
            return tc.result, tc.is_error

        if s.ended:
            return "That debrief is done.", calls
        m, st = s.memory, s.st
        if _NO_SAVE.search(text) and not _YES.search(text):
            call("end_call", reason="discarded")
            return "Okay, nothing saved.", calls

        if not st["account"]:
            hit = _ACC_WORD.search(text)
            if not hit:
                m["early"] = m.get("early", []) + [text]
                return "Which account was it?", calls
            r, err = call("find_account", name=hit.group(1).replace(" ", ""))
            if err:
                if "belongs to" in r["error"]:
                    call("end_call", reason="nothing_to_save")
                    return r["error"].replace("You can't change it; suggest the rep sends them a note.", "I can't update it from your login. You could send them a note with what you heard."), calls
                return "Northwind Logistics or Northstar Foods?" if "single" in r["error"] else "Which account was it?", calls
            for earlier in m.pop("early", []):
                self._extract(s, earlier, call)

        if m.get("awaiting") == "confirm" and _YES.search(text) and not self._has_values(text):
            r, err = call("save_update")
            if err:
                return "Sorry, I couldn't save that yet. " + r["error"], calls
            return f"Saved to {st['accounts'][st['account']]['name']}. Good luck with the next step.", calls

        if m.get("awaiting") == "unsure":
            u = m.pop("unsure")
            m["awaiting"] = None
            if not _BLANK.search(text) and not re.search(r"^\W*(no|nope)\b", text, re.I):
                if u["field"] == "amount_inr" and parse_inr(text):
                    call("propose_change", field="amount_inr", value=parse_inr(text), quote=text.strip())
                elif u["field"] == "close_date" and parse_day(text, TODAY):
                    call("propose_change", field="close_date", value=parse_day(text, TODAY).isoformat(), quote=text.strip())
                elif u["field"] == "competitor" and _YES.search(text):
                    call("propose_change", field="competitor", value=u["value"], quote=u["quote"])
            elif u["field"] == "amount_inr" and st["pending"].get("stage") in ("proposal", "negotiation", "closed_won"):
                m["dropped_stage"] = st["pending"]["stage"]
                call("discard_change", field="stage")
            m["corrected"] = True
        elif m.get("awaiting") == "confirm" and _BLANK.search(text):
            for f, pat in FIELD_WORDS:
                if re.search(pat, text, re.I) and f in st["pending"]:
                    call("discard_change", field=f)
            m["corrected"] = True
        elif m.get("awaiting") == "confirm" and re.search(r"\b(actually|make it|change it|instead|no,? it'?s|correction)\b", text, re.I):
            self._correct(s, text, call)
        elif m.get("awaiting") == "needs" and m.get("need"):
            self._answer_need(s, text, m["need"], call)
        if not m.pop("corrected", False):
            self._extract(s, text, call)

        if m.get("unsure") and m.get("awaiting") != "unsure":
            u = m["unsure"]
            m["awaiting"] = "unsure"
            return f"You said \"{u['quote']}\". " + ASK_UNSURE[u["field"]].format(c=u.get("value", "")), calls
        r, _ = call("check_stage")
        if r.get("missing") and not (m.get("dropped_stage") and r["missing"] == ["amount_inr"]):
            need = r["missing"][0]
            m.update(awaiting="needs", need=need)
            stage = r["stage"].replace("_", " ")
            return {"amount_inr": f"For {stage}, what's the deal value?", "close_date": f"For {stage}, when do they expect to sign?",
                    "po_number": "Great news. What's the purchase order number?", "loss_reason": "Sorry to hear that. Why did we lose it?"}[need], calls
        if not st["pending"] and m.get("dropped_stage"):
            call("end_call", reason="nothing_to_save")
            return (f"Okay. Without a value I can't move it to {m.pop('dropped_stage').replace('_', ' ')}, so I haven't changed the record. "
                    "Call back with the value when you have it."), calls
        if not st["pending"]:
            if _NOTHING.search(text):
                call("end_call", reason="nothing_to_save")
                return "Okay, nothing to update. Thanks.", calls
            return "Anything to update: stage, value, next step or close date?", calls
        if m.get("dropped_stage") and "stage" not in st["pending"]:
            note = f"Without a value I can't move it to {m.pop('dropped_stage').replace('_', ' ')}, so the stage stays as it is. "
        else:
            note = ""
        if not st["pending"]:
            call("end_call", reason="nothing_to_save")
            return note + "Nothing else to update, so I haven't changed the record.", calls
        r, _ = call("get_changes")
        m["awaiting"] = "confirm"
        lines = "; ".join(f"{x['field'].replace('_inr', '').replace('_', ' ')} {x['now']}" for x in r["changes"])
        return f"{note}For {r['account']}: {lines}. Shall I save that?", calls

    @staticmethod
    def _has_values(text: str) -> bool:
        return bool(parse_inr(text) or parse_day(text, TODAY) or re.search(r"\b(change|actually|no,|not |instead)\b", text, re.I))

    def _correct(self, s, text, call):
        """'Actually make it 8 January' / 'make it 14 lakh': change the value just read back."""
        q, pend = text.strip(), s.st["pending"]
        day, amt = parse_day(q, TODAY), parse_inr(q)
        if day:
            field = "close_date" if "close_date" in pend and not re.search(r"\b(visit|call|meeting|next step)\b", q, re.I) else ("next_step_date" if "next_step_date" in pend else "close_date")
            call("propose_change", field=field, value=day.isoformat(), quote=q)
        if amt:
            call("propose_change", field="amount_inr", value=amt, quote=q)
        s.memory["corrected"] = True

    def _answer_need(self, s, text, need, call):
        q = text.strip()
        if need == "amount_inr" and parse_inr(q):
            call("propose_change", field="amount_inr", value=parse_inr(q), quote=q)
        elif need == "close_date" and parse_day(q, TODAY):
            call("propose_change", field="close_date", value=parse_day(q, TODAY).isoformat(), quote=q)
        elif need == "po_number" and (p := re.search(r"(\d{4,8})", q)):
            call("propose_change", field="po_number", value="PO-" + p.group(1), quote=q)
        elif need == "loss_reason":
            call("propose_change", field="loss_reason", value=q.rstrip("."), quote=q)
        s.memory["need"] = None

    def _extract(self, s, text, call):
        st = s.st
        cur = {**st["accounts"][st["account"]]["opportunity"], **st["pending"]}
        order = st["stages"]
        for stage, pat in STAGE_WORDS:
            if re.search(pat, text, re.I) and stage != cur["stage"] and (stage.startswith("closed") or order.index(stage) > order.index(cur["stage"])):
                call("propose_change", field="stage", value=stage, quote=re.search(pat, text, re.I).group(0))
                break
        for cl in _clauses(text):
            amt = parse_inr(_PO.sub(" ", cl))            # a PO number isn't an amount
            day = parse_day(cl, TODAY)
            hedged = bool(_HEDGE.search(cl))
            if hedged and (amt or re.search(r"\d+\s*(lakh|crore)", cl, re.I)) and not s.memory.get("unsure"):
                s.memory["unsure"] = {"field": "amount_inr", "quote": cl}
                amt = None
            if hedged and day and _CLOSE.search(cl) and not s.memory.get("unsure"):
                s.memory["unsure"] = {"field": "close_date", "quote": cl}
                day = None
            if amt and not re.search(r"\b(discount|off|budget of|their budget|competitor|zentrix|oakline|fleetora) ", cl, re.I):
                piece = next((p for p in re.split(r",\s*", cl) if parse_inr(p) == amt), cl)   # quote just the part that says it
                call("propose_change", field="amount_inr", value=amt, quote=piece)
            if day and _CLOSE.search(cl):
                call("propose_change", field="close_date", value=day.isoformat(), quote=cl)
            elif _NEXT.search(cl) and not re.search(r"\b(went with|lost|signed)\b", cl, re.I):
                step = cl[_NEXT.search(cl).start():]          # from where the next step starts, not the whole sentence
                step = re.sub(r"^(and |so |then )", "", step, flags=re.I)
                step = re.sub(r"\b(next step is( to)?|i[’']ll|i will|we[’']ll|we will|i[’']m going to|we[’']re going to|plan to)\s+", "", step, flags=re.I).strip()
                step = re.sub(r"\s+is\s*$|\s+is (on|for)\b.*$", "", step, flags=re.I).strip()
                step = re.sub(r"(?<=\S)\s+(on|by|next|this|tomorrow|end of)\b.*$", "", step, flags=re.I).strip() if day else step
                step = re.sub(r"\s+is\s*$", "", step, flags=re.I).strip()
                if step:
                    call("propose_change", field="next_step", value=step, quote=cl)
                if day:
                    call("propose_change", field="next_step_date", value=day.isoformat(), quote=cl)
            for c in st["competitors"]:
                if re.search(rf"\b{c}\b", cl, re.I) and not re.search(r"\b(not|n[’']t|no longer|any ?more|stopped|dropped|ruled out)\b", _HEDGE.sub("", cl), re.I):
                    if _HEDGE.search(cl) or re.search(r"\bnot sure\b", text, re.I):
                        s.memory.setdefault("unsure", {"field": "competitor", "quote": cl, "value": c})
                    else:
                        call("propose_change", field="competitor", value=c, quote=cl)
        dm = _DM.search(text) or re.search(r"\b((?:Dr|Mr|Ms|Mrs)\.? [A-Z]\w+|[A-Z][a-z]+ [A-Z][a-z]+)\b[^.]{0,40}?\b(?:he|she|they)[’']?(?:s| is| are) the one who (?:signs off|decides|has the final say)", text)
        if dm:
            who = next(g for g in dm.groups() if g).strip()
            call("propose_change", field="decision_maker", value=who, quote=dm.group(0))
        po = _PO.search(text)
        if po:
            call("propose_change", field="po_number", value="PO-" + po.group(1), quote=po.group(0))
        if (st["pending"].get("stage") == "closed_lost") and not st["pending"].get("loss_reason"):
            lr = re.search(r"\b(?:because|since)\s+(.{4,80}?)(?:[.!?]|$)", text, re.I) or _LOSS.search(text)
            if lr:
                reason = next(g for g in lr.groups() if g).strip()
                call("propose_change", field="loss_reason", value=reason, quote=reason)


class LLMBrain:
    name = "llm"
    MAX_STEPS = 8

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.tools = to_openai_tools(TOOL_SCHEMAS)

    def respond(self, s: DebriefCall, text: str) -> tuple[str, list[ToolCall]]:
        if s.ended:
            return "That debrief is done.", []
        system = SYSTEM.format(company=CRM["company"], rep=CRM["rep"]["name"], today=CRM["today"])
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


__all__ = ["DebriefCall", "LLMBrain", "MockBrain", "make_brain", "take_turn", "say_inr", "say_day"]
