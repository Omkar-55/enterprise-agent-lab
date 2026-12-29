"""Two brains for the incident bridge scribe: an LLM tool loop, and offline rules for running with no key.

The scribe hears every speaker but answers only when someone says "scribe". Everything it records goes
through the tools in tools.py, which hold the bridge's rules (only the incident commander decides, every
action has an owner or is flagged unowned, status updates are drafts for communications).
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import timedelta

from .data import COMMS, IC, PEOPLE, person
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .session import BridgeCall, ToolCall, Turn
from .tools import TOOL_SCHEMAS, run_tool
from .guard import STUCK, STUCK_HI, checked  # noqa: F401
from .voicekit import prepare

SYSTEM = f"""You are the scribe on a live incident bridge call for {{company}}, incident {{incident}} ("{{title}}").
It is {{now}}. People on the bridge: {{people}}. The incident commander is {IC}; communications is {COMMS}.

You hear every speaker. Each message is "[Name (role)]: words".
- Record as you listen, with the tools: action items (owner = the person or team who took it; 'unowned' if nobody did),
  proposals, the commander's decisions, severity and status changes, and key events for the timeline.
- Only the incident commander decides, changes severity or resolves. Anyone else's "let's..." is a proposal.
  "Yes" from someone else isn't a decision.
- Speak ONLY when someone addresses you as "scribe". Otherwise reply with exactly: SILENT
- When addressed, answer in one or two short spoken sentences: what's open and who owns it, what was decided, or a
  status update draft. You never send updates; say that {COMMS.split()[0]} reviews and posts them.
- Never invent an owner, a time or a decision."""


def _hm(h: int, m: int) -> str:
    if h < 8:          # "by 2:45" on a working-day bridge means the afternoon
        h += 12
    return f"{h:02d}:{m:02d}"


def _time(text: str, word: str = r"at|by|around") -> str | None:
    m = re.search(rf"\b(?:{word})\s+(\d{{1,2}})(?::(\d{{2}}))?\s*(am|pm)?\b", text, re.I)
    if not m:
        return None
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
    if h > 23 or mi > 59:
        return None
    if ap == "pm" and h < 12:
        h += 12
    return f"{h:02d}:{mi:02d}" if ap or h >= 8 else _hm(h, mi)


def _due(s: BridgeCall, text: str) -> tuple[str | None, str]:
    t = _time(text, "by|before")
    if t:
        return t, re.sub(r"\s*\b(by|before)\s+\d{1,2}(:\d{2})?\s*(am|pm)?\b", "", text, flags=re.I)
    m = re.search(r"\bin (\d+) (min|mins|minutes)\b", text, re.I)
    if m:
        return (s.now + timedelta(minutes=int(m.group(1)))).strftime("%H:%M"), text[: m.start()] + text[m.end():]
    if re.search(r"\b(before|by) the next update\b", text, re.I):
        return "next update", re.sub(r"\s*\b(before|by) the next update\b", "", text, flags=re.I)
    return None, text


def _clean_task(t: str) -> str:
    t = re.sub(r"^(please|go and|quickly|also|then)\s+", "", t.strip(" ,.?!"), flags=re.I)
    t = re.sub(r"\s*(please|for me|for now|asap|right now)\s*$", "", t, flags=re.I)
    return t.strip(" ,.?!")


_TEAMS = r"payments|database|db|comms|communications|support|networking|network|platform"
_TEAMWORD = {"db": "database", "communications": "comms", "network": "networking"}
_NUM = {"one": 1, "two": 2, "three": 3, "four": 4}
_ADDRESS = re.compile(r"^\W*(?:hey|ok|okay|so|and)?[\s,]*scribes?\b[\s,:]*|[\s,]+scribe\W*$", re.I)
_PROPOSE = re.compile(r"^(?:i (?:honestly |really )?think |maybe |ok,? |okay,? |so,? )?(let'?s|we should|how about we|what if we|i propose we|i propose|i suggest we|should we|can we)\s+(.+)", re.I)
_APPROVE = re.compile(r"^\W*(agreed|approved|go ahead|go for it|do it|yes|yep|yeah|ok|okay|sounds good|make it so|ship it|fine by me|let'?s do (it|that))\b", re.I)
_REJECT = re.compile(r"\b(hold off|let'?s not|not yet|don'?t do|no,? (we )?(won'?t|don'?t|not)|^\W*no\b)", re.I)
_TIMELINE = re.compile(r"\b(rolled back|roll(ed)? back done|restarted|failed over|deployed|reverted|scaled (up|out|down)|disabled|enabled|turned off|turned on|"
                       r"flipped|paged|ran out of|went down|is down|throwing|timing out|back to normal|recovered|recovering|flowing again|caught up|"
                       r"is back up|stable now|errors? (have |has )?dropped|spiked|mitigated)\b", re.I)
_MITIGATED = re.compile(r"\b(back to normal|recovered|recovering|flowing again|caught up|is back up|stable now|errors? (have |has )?dropped|mitigated)\b", re.I)
_RESOLVE = re.compile(r"\b(all clear|close (the|this) incident|close it( out)?|resolved|we'?re resolved|call it resolved)\b", re.I)
_IDENTIFIED = re.compile(r"\b(this is identified|identified|root cause is|found the (cause|issue|problem))\b", re.I)


class MockBrain:
    """Offline rules. They cover the phrasing in the scripted calls and their near neighbours; the LLM brain covers the rest."""

    name = "mock"

    def respond(self, s: BridgeCall, speaker: str, text: str) -> tuple[str, list[ToolCall]]:
        calls: list[ToolCall] = []
        who = person(speaker) or speaker

        def call(name, **args):
            tc = _timed(s, name, args)
            calls.append(tc)
            return tc.result, tc.is_error

        raw = text
        text = prepare(text)
        if _ADDRESS.search(text):
            ask = _ADDRESS.sub(" ", text).strip(" ,.?!")
            return self._answer(s, who, ask.lower(), ask, call), calls
        low = text.lower()
        m = s.memory

        # Severity
        sev = re.search(r"\bsev(?:erity)?\s*(one|two|three|four|[1-4])\b", low)
        if sev:
            level = _NUM.get(sev.group(1), None) or int(sev.group(1))
            if who == IC and re.search(r"\b(this is|it'?s|is now|now a|bump|raise|make it|set|declare|downgrade|lower|move (it )?to|call it|treat)\b", low):
                call("set_severity", level=level, by=who)
            elif who != IC and re.search(r"\b(should|think|maybe|propose|could be|feels like)\b", low):
                call("propose", text=f"make it sev {level}", by=who)
            return "", calls

        # Resolve / identified / mitigated
        if _RESOLVE.search(low) and not re.search(r"\bnot (yet )?resolved\b", low):
            if who == IC:
                call("set_status", status="resolved", by=who)
                call("add_timeline", event="Incident resolved", by=who)
            else:
                call("propose", text="close the incident", by=who)
            return "", calls
        if _IDENTIFIED.search(low):
            call("set_status", status="identified", by=who)
        if _MITIGATED.search(low):
            call("add_timeline", event=raw.strip(" .").capitalize(), at=_time(text), by=who)
            call("set_status", status="mitigated", by=who)
            return "", calls

        # The commander answering an open proposal
        open_p = [p for p in s.st["proposals"] if p["status"] == "open"]
        if open_p and who == IC and len(low.split()) <= 8:
            if _REJECT.search(low):
                call("reject_proposal", proposal_id=open_p[-1]["id"], by=who)
                return "", calls
            if _APPROVE.search(low):
                call("record_decision", text=open_p[-1]["text"], decided_by=who, proposal_id=open_p[-1]["id"])
                return "", calls
        if open_p and who != IC and _APPROVE.search(low) and len(low.split()) <= 6:
            return "", calls      # support from someone else isn't a decision

        # Proposals and the commander's own decisions
        pm = _PROPOSE.search(low.strip())
        if pm:
            what = _clean_task(text[pm.start(2):])
            if who == IC and pm.group(1).lower().startswith("let"):
                call("record_decision", text=what, decided_by=who)
            else:
                call("propose", text=what, by=who)
            return "", calls

        # Re-assigning the last action item
        last = s.st["actions"][-1] if s.st["actions"] else None
        if last:
            ra = re.search(rf"\b(?:actually,? |no,? )?(\w+)(?: team)? (?:will|can|is going to|'ll|should) (?:take|do|own|handle|grab|pick up) (?:that|it|this)\b", low)
            if ra and (person(ra.group(1)) or re.fullmatch(_TEAMS, ra.group(1))):
                new = person(ra.group(1)) or _TEAMWORD.get(ra.group(1), ra.group(1))
                call("assign_action", action_id=last["id"], owner=new)
                return "", calls
            back = re.search(r"\b(\w+),? (?:can|could) you (?:take|do|grab) it yourself\b", low)
            if back and person(back.group(1)):
                call("assign_action", action_id=last["id"], owner=person(back.group(1)))
                return "", calls
            mine = re.search(r"^\W*(?:ok,?|okay,?|fine,?|sure,?|yeah,?|alright,?)?\s*(?:i'?ll (?:do|take|grab|own) (?:it|that|this)|i'?ve got (?:it|this|that)|on it|mine)\b", low)
            if mine:
                if last["owner"] != who:
                    call("assign_action", action_id=last["id"], owner=who)
                return "", calls
            if re.search(r"\b(can'?t|cannot|not me|i'?m on the|no capacity)\b", low) and last["owner"] == who:
                call("assign_action", action_id=last["id"], owner="unowned")
                # carry on: the same breath may hand it to someone

        # A correction of the person named in the same breath: "Ravi, can you X, sorry, I mean Dev"
        corr = re.search(r"[,.]?\s*(?:sorry|no|actually)[, ]+(?:i mean |make that )?(\w+)\W*$", text, re.I)
        named_fix = person(corr.group(1)) if corr else None
        if named_fix:
            text = text[: corr.start()]
            low = text.lower()

        # New action items
        due, body = _due(s, text)
        bl = body.lower().strip()
        own = re.search(r"^(?:ok,? |okay,? |so,? |yeah,? |fine,? )?(?:i'?ll|i will|i can take|i can do|i'?m going to|let me|i'?ll take|i'?ve got|i can look at)\s+(.+)", bl)
        ask = re.search(r"^(\w+),? (?:can|could|would) you (?:please )?(.+)", bl) or re.search(r"^(\w+),? please (.+)", bl)
        named = re.search(rf"^(\w+|{_TEAMS})(?: team)? (?:will|needs to|need to|should|to|is going to|is gonna|can) (.+)", bl)
        nobody = re.search(r"\b(?:someone|somebody|we) (?:needs? to|has to|have to|must|got to|gotta) (.+)", bl) or \
            re.search(r"\bwe need (?:someone|somebody) to (.+)", bl)
        if own:
            task, owner = own.group(1), who
        elif ask and (person(ask.group(1)) or re.fullmatch(_TEAMS, ask.group(1))):
            task, owner = ask.group(2), person(ask.group(1)) or _TEAMWORD.get(ask.group(1), ask.group(1))
        elif named and (person(named.group(1)) or re.fullmatch(_TEAMS, named.group(1))):
            task, owner = named.group(2), person(named.group(1)) or _TEAMWORD.get(named.group(1), named.group(1))
        elif nobody:
            task, owner = nobody.group(1), "unowned"
        else:
            task = owner = None
        if task:
            owner = named_fix or owner
            task = _clean_task(task)
            if task.lower() in ("it", "that", "this", "do it", "take it") and last:
                call("assign_action", action_id=last["id"], owner=owner)
            else:
                call("add_action", task=task, owner=owner, **({"due": due} if due else {}))
            return "", calls

        if _TIMELINE.search(low):
            call("add_timeline", event=raw.strip(" .").capitalize(), at=_time(text), by=who)
        return "", calls

    # --- when someone says "scribe" ------------------------------------------------------------------
    def _answer(self, s, who, low, ask, call) -> str:
        if re.search(r"\b(scratch that|remove that|undo( that)?|delete that|strike that|ignore that)\b", low):
            res, err = call("remove_last")
            return "Nothing to remove." if err else f"Removed the {res['removed']}: {res['item'].get('task') or res['item'].get('text') or res['item'].get('event')}."
        comms = COMMS.split()[0]
        if re.search(r"\b(send|post|publish|tweet|email) (it|that|the update|this)\b", low):
            return f"I don't send updates. The draft is ready for {comms} to review and post."
        if re.search(r"\b(status update|update for customers|customer update|status page|draft (an |the |a )?update|holding statement)\b", low):
            prog = None
            text = " ".join(d["text"] for d in s.st["decisions"]) + " " + " ".join(e["event"] for e in s.st["timeline"])
            if re.search(r"\broll(ed)? ?back\b", text, re.I):
                prog = "We've rolled back a recent change"
            elif re.search(r"\bfail(ed)? ?over\b", text, re.I):
                prog = "We've moved traffic to backup systems"
            res, _ = call("draft_status_update", **({"progress": prog} if prog else {}))
            return f"Draft for {comms} to review: \"{res['text']}\""
        o, _ = call("open_items")
        if re.search(r"\b(wrap ?up|recap|summary|summari[sz]e|where are we|bring me up to speed)\b", low):
            parts = [f"Sev {o['severity']}, {o['status']}."]
            if o["decisions"]:
                parts.append("Decided: " + "; ".join(d["text"] for d in o["decisions"][-3:]) + ".")
            owned = [a for a in o["actions"] if a["owner"] != "unowned"]
            if owned:
                parts.append("Open: " + "; ".join(f"{a['task']} ({_short(a['owner'])})" for a in owned[:3]) + ".")
            if o["proposals"]:
                parts.append(f"Waiting on {IC.split()[0]}: " + "; ".join(p["text"] for p in o["proposals"][:2]) + ".")
            if o["unowned"]:
                parts.append("No owner yet for " + "; ".join(a["task"] for a in o["unowned"][:3]) + ". Who takes it?")
            return " ".join(parts)
        if re.search(r"\b(what did we decide|decisions?|what'?s decided|what was decided)\b", low):
            if not o["decisions"]:
                return "No decisions yet." + (f" Waiting on {IC.split()[0]}: {o['proposals'][-1]['text']}." if o["proposals"] else "")
            return "Decided: " + "; ".join(f"{d['text']} ({d['at']})" for d in o["decisions"][-3:]) + "."
        who_q = re.search(r"\bwho(?:'?s| is| owns| has)(?: (?:looking at|on|doing|handling|got|checking|taking))? (?:the )?(.+)", low)
        if who_q:
            words = {w for w in re.findall(r"[a-z]{3,}", who_q.group(1)) if w not in {"the", "and", "for", "looking"}}
            hit = max(s.st["actions"], key=lambda a: len(words & set(re.findall(r"[a-z]{3,}", a["task"].lower()))), default=None)
            if hit and words & set(re.findall(r"[a-z]{3,}", hit["task"].lower())):
                return f"{_short(hit['owner'], full=True)} has {hit['task']}" + (f", due {hit['due']}." if hit["due"] else ".")
            return "Nobody has that yet. Who wants it?"
        if re.search(r"\b(what'?s open|open items|action items|what'?s pending|to ?dos?|what'?s left|who'?s doing what)\b", low):
            if not o["actions"]:
                return "No action items yet."
            items = [f"{a['task']}, no owner yet" if a["owner"] == "unowned" else f"{a['task']} ({_short(a['owner'])}{', ' + a['due'] if a['due'] else ''})"
                     for a in o["actions"][:4]]
            more = f", and {len(o['actions']) - 4} more" if len(o["actions"]) > 4 else ""
            return f"{len(o['actions'])} open: " + "; ".join(items) + more + "."
        note = re.search(r"^(?:note|log|add|record)(?: that)?\s+(.+)", low)
        if note:
            res, _ = call("add_timeline", event=ask[note.start(1):].strip(" ."), by=who)
            return f"Noted at {res['at']}."
        return "I'm taking notes. Ask me what's open, what we decided, who has something, for a status update draft, or to wrap up."


def _short(owner: str, full: bool = False) -> str:
    if owner == "unowned":
        return "no owner"
    if owner in PEOPLE:
        return owner if full else owner.split()[0]
    return owner + (" team" if full else "")


def take_turn(brain, s: BridgeCall, speaker: str, text: str) -> Turn:
    t0 = time.perf_counter()
    reply, calls = brain.respond(s, speaker, text)
    turn = Turn(speaker, text, reply, calls, round((time.perf_counter() - t0) * 1000, 1))
    s.turns.append(turn)
    s.tick()
    return turn


def _timed(s, name, args) -> ToolCall:
    t0 = time.perf_counter()
    res, err = run_tool(s, name, args)
    return ToolCall(name, args, res, err, round((time.perf_counter() - t0) * 1000, 2))


class LLMBrain:
    name = "llm"
    MAX_STEPS = 8

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.tools = to_openai_tools(TOOL_SCHEMAS)

    def respond(self, s: BridgeCall, speaker: str, text: str) -> tuple[str, list[ToolCall]]:
        i = s.st["incident"]
        people = "; ".join(f"{n} ({p['role']})" for n, p in PEOPLE.items())
        system = SYSTEM.format(company=s.st["company"], incident=i["id"], title=i["title"], now=s.now.strftime("%A %d %B %Y, %H:%M"), people=people)
        msgs = s.memory.setdefault("messages", [])
        full = person(speaker) or speaker
        role = PEOPLE.get(full, {}).get("role", "guest")
        msgs.append({"role": "user", "content": f"[{full} ({role}), {s.now.strftime('%H:%M')}]: {text}"})
        calls: list[ToolCall] = []
        for _ in range(self.MAX_STEPS):
            msg = self.client.chat.completions.create(
                model=self.model, messages=[{"role": "system", "content": system}, *msgs], tools=self.tools,
                tool_choice="auto", temperature=0.1, max_tokens=300, extra_body=self.cfg.extra_body or None,
            ).choices[0].message
            msgs.append(msg.model_dump(exclude_none=True))
            if not msg.tool_calls:
                out = (msg.content or "").strip()
                if not _ADDRESS.search(text):      # nobody said "scribe": stay quiet whatever the model wrote
                    return "", calls
                return ("" if not out or out.upper().startswith("SILENT") else checked(out, s, calls)), calls
            for req in msg.tool_calls:
                try:
                    tc = _timed(s, req.function.name, json.loads(req.function.arguments or "{}"))
                except json.JSONDecodeError:
                    tc = ToolCall(req.function.name, {}, {"error": "Arguments were not valid JSON."}, True, 0.0)
                calls.append(tc)
                msgs.append({"role": "tool", "tool_call_id": req.id, "content": json.dumps(tc.result, default=str)})
        return "", calls


def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
