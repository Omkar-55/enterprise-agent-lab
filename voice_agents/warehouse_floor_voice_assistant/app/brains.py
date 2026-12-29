"""LLM brain and offline brain for the floor assistant. Both call the same tools."""

from __future__ import annotations

import json
import os
import re
import time

from .normalize import extract_bin, extract_numbers, words_to_numbers
from .session import ShiftSession, ToolCall, Turn
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .tools import TOOL_SCHEMAS, run_tool, worker_name
from .guard import STUCK, STUCK_HI, checked  # noqa: F401

SYSTEM_TEMPLATE = """You are the hands-free voice assistant for staff on the floor of distribution centre BLR-DC1.
You are talking to {name} (worker id {worker_id}) through a headset. Their words reach you through speech-to-text
in a noisy building, so expect recognition errors. Your replies are spoken aloud.

How to speak:
- Very short: one sentence, about 20 words. They are carrying stock and can't look at a screen.
- Reply in the language the worker uses. If they speak Hindi or Hinglish, reply in simple Hindi.
- Say bin codes in parts, e.g. A12-03 as "A twelve, zero three". Never read SKU codes; use item names.
- No lists, markdown or emoji.

Rules (the tools also enforce these):
- Before confirm_pick, the worker must read the two check digits on the bin label. If they haven't, ask for them.
  Never invent or guess check digits.
- If they picked fewer than asked, confirm with the real quantity; the shortage is logged automatically.
- For any injury, call report_incident straight away with type injury (location "unknown" if not given yet),
  tell them help is coming, then ask where they are and add it with update_incident.
  For spills or blocked aisles, log it and tell them to cone off the area.
- Count differences above the threshold go to the supervisor; tell the worker it's pending approval.
- If you don't know the item, use find_item. Don't make up stock numbers or locations."""

def take_turn(brain, session: ShiftSession, text: str) -> Turn:
    t0 = time.perf_counter()
    reply, calls = brain.respond(session, text)
    turn = Turn(user=text, agent=reply, tool_calls=calls, latency_ms=round((time.perf_counter() - t0) * 1000, 1))
    session.turns.append(turn)
    return turn


def _timed_tool(session, name: str, args: dict) -> ToolCall:
    t0 = time.perf_counter()
    result, is_err = run_tool(session, name, args)
    return ToolCall(name=name, args=args, result=result, is_error=is_err, ms=round((time.perf_counter() - t0) * 1000, 2))


class LLMBrain:
    """Tool-calling LLM over any OpenAI-compatible API (OpenRouter by default)."""

    name = "llm"
    MAX_STEPS = 6

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.tools = to_openai_tools(TOOL_SCHEMAS)

    def _create(self, system: str, messages: list):
        return self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, *messages],
            tools=self.tools,
            tool_choice="auto",
            temperature=0.2,
            max_tokens=300,
            extra_body=self.cfg.extra_body or None,
        )

    def respond(self, session: ShiftSession, text: str) -> tuple[str, list[ToolCall]]:
        system = SYSTEM_TEMPLATE.format(name=worker_name(session.worker_id), worker_id=session.worker_id)
        messages: list = session.memory.setdefault("messages", [])
        messages.append({"role": "user", "content": text})
        calls: list[ToolCall] = []
        for _ in range(self.MAX_STEPS):
            msg = self._create(system, messages).choices[0].message
            messages.append(msg.model_dump(exclude_none=True))
            if not msg.tool_calls:
                return checked((msg.content or "").strip() or "Sorry, say that again?", session, calls), calls
            for req in msg.tool_calls:
                try:
                    tc = _timed_tool(session, req.function.name, json.loads(req.function.arguments or "{}"))
                except json.JSONDecodeError:
                    tc = ToolCall(req.function.name, {}, {"error": "Arguments were not valid JSON."}, True, 0.0)
                calls.append(tc)
                messages.append({"role": "tool", "tool_call_id": req.id, "content": json.dumps(tc.result)})
        return STUCK, calls


# ----------------------------------------------------------------------------------------
def speak_bin(b: str) -> str:
    """A12-03 -> 'aisle A, rack 12, level 3', which is easier to catch over floor noise."""
    m = re.match(r"([A-Z])(\d{2})-(\d{2})", b)
    if not m:
        return b
    return f"aisle {m.group(1)}, rack {int(m.group(2))}, level {int(m.group(3))}"


_INCIDENT = re.compile(r"\b(nearly hit|almost hit|near miss|spill|spilt|spilled|leak|broken|damaged|blocked|injur|hurt|fell|fall|bleeding|cut my|forklift|fault|not working|near miss|jam)", re.I)
_NEXT = re.compile(r"(\b(next pick|next task|what'?s next|my next|what do i pick|agla|next one)\b|^\W*next\W*$)", re.I)
_PICKED = re.compile(r"\b(picked|got|done|confirm|took)\b", re.I)
_STOCK = re.compile(r"\b(how many|how much|stock|available|left|kitna|kitne|where|location|kahan|find)\b", re.I)
_COUNT = re.compile(r"\b(count|counted|counting)\b", re.I)
_REPEAT = re.compile(r"\b(repeat|say (that )?again|come again|pardon)\b", re.I)
_YES = re.compile(r"\b(yes|yeah|yep|ok|okay|haan|sure)\b", re.I)
_NUMWORD = r"(\d+|zero|oh|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty)"
# "picked five, no sorry, six": keep the corrected number only
_SELF_FIX = re.compile(r"\b" + _NUMWORD + r"[,.]?\s+(?:no[,.]?\s+sorry|no|sorry|i mean|actually)[,.]?\s+(?=" + _NUMWORD + r"\b)", re.I)


def clean_floor_speech(text: str) -> str:
    """Fix what headsets and recognisers commonly do: same-breath corrections, 'for'/'to' heard for four/two
    after 'check', and 'dash' read out inside a bin code."""
    t = _SELF_FIX.sub("", text)
    t = re.sub(r"\b(check(?:\s*digits?)?\s+)for\b", r"\1four", t, flags=re.I)
    t = re.sub(r"\b(check(?:\s*digits?)?\s+)(to|too)\b", r"\1two", t, flags=re.I)
    return re.sub(r"\s+\b(dash|hyphen)\b\s+", " ", t, flags=re.I)


_FILLER = re.compile(r"\b(how many|how much|do we have|we have|is there|are there|any|left|in stock|stock|of|the|available|where|is|are|kitna|kitne|hai|kahan|find|me|please|can you|location|for)\b", re.I)


class MockBrain:
    """Rule-based stand-in so the demo, tests and evals run with no key. English only."""

    name = "mock"

    def respond(self, s: ShiftSession, text: str) -> tuple[str, list[ToolCall]]:
        reply, calls = self._respond(s, text)
        s.memory["last_reply"] = reply
        return reply, calls

    def _respond(self, s: ShiftSession, text: str) -> tuple[str, list[ToolCall]]:
        m = s.memory
        calls: list[ToolCall] = []

        def call(name, **args):
            tc = _timed_tool(s, name, args)
            calls.append(tc)
            return tc.result, tc.is_error

        text = clean_floor_speech(text)
        low = text.lower()
        if _REPEAT.search(low) and m.get("last_reply"):
            return m["last_reply"], calls

        # Safety first: incidents win over everything else.
        awaiting = m.get("awaiting")
        if _INCIDENT.search(low) or awaiting == "incident_location":
            if awaiting == "incident_location":
                inc = m.pop("pending_incident")
                loc = extract_bin(text) or self._area(text.lower()) or text.strip()
                if m.get("pending_incident_id"):
                    # the injury was already raised; just add where it is
                    m["awaiting"] = None
                    res, _ = call("update_incident", incident_id=m.pop("pending_incident_id"), location=loc)
                    return f"Thanks, I've sent {loc} to your supervisor. Help is on the way, stay where you are.", calls
            else:
                inc = self._classify_incident(low, text)
                loc = extract_bin(text) or self._area(low)
                if not loc:
                    m["awaiting"] = "incident_location"
                    m["pending_incident"] = inc
                    if inc["type"] == "injury":
                        # don't wait for a location to raise the alarm
                        res, _ = call("report_incident", location="unknown, worker on headset", **inc)
                        m["pending_incident_id"] = res["incident_id"]
                        return f"I've alerted your supervisor and first aid, incident {res['incident_id']}. Where are you?", calls
                    return "Got it. Which bin or area is it at?", calls
            m["awaiting"] = None
            res, err = call("report_incident", location=loc, **inc)
            if err:
                return "I couldn't log that. Please call your supervisor on the radio.", calls
            extra = f" {res['instruction']}" if res.get("instruction") else ""
            paged = " Supervisor paged." if res.get("supervisor_paged") else ""
            return f"Logged {res['type'].replace('_', ' ')} at {speak_bin(loc) if extract_bin(loc) else loc}.{paged}{extra}", calls

        # Pick confirmation (may span two utterances: quantity, then check digits)
        if awaiting == "check_digits" or (_PICKED.search(low) and (s.current_task or m.get("pending_qty") is not None)):
            nums = extract_numbers(text)
            check = self._check_digits(text)
            if awaiting != "check_digits":
                if not s.current_task:
                    return "Ask me for your next pick first.", calls
                qty = nums[0] if nums else m.get("task_qty")
                m["pending_qty"] = qty
                if check is None and len(nums) >= 2:
                    check = f"{nums[1]:02d}"
            else:
                check = check or (f"{nums[-1]:02d}" if nums else None)
            if check is None:
                m["awaiting"] = "check_digits"
                return "Read me the two check digits on the bin label.", calls
            res, err = call("confirm_pick", task_id=s.current_task, picked_qty=int(m["pending_qty"]), check_digits=check)
            if err:
                m["awaiting"] = "check_digits" if "Check digits" in res["error"] else None
                if "Check digits" in res["error"]:
                    return "Those check digits don't match. Are you at the right bin? Read them again.", calls
                return f"I couldn't confirm that: {res['error']}", calls
            m["awaiting"] = None
            m.pop("pending_qty", None)
            s.current_task = None
            short = f" Short by {res['shortage_exception']['short_by']}, I've raised an exception for replenishment." if res.get("shortage_exception") else ""
            return f"Confirmed {res['picked_qty']}.{short} Say next pick when ready.", calls

        if _NEXT.search(low) or (awaiting == "offer_next" and _YES.search(low)):
            res, _ = call("next_pick")
            t = res.get("task")
            if not t:
                return "No more picks for you. Check with your supervisor for the next wave.", calls
            m["task_qty"] = t["qty"]
            return f"Go to {speak_bin(t['bin'])}. Pick {t['qty']} {t['item']}.", calls

        if _COUNT.search(low):
            b = extract_bin(text)
            nums = extract_numbers(text)
            if not b or not nums:
                return "Tell me the bin and the count, like: counted forty eight at A twelve zero three.", calls
            res, err = call("submit_cycle_count", bin=b, counted_qty=nums[-1])
            if err:
                return f"I couldn't post that count: {res['error']}", calls
            if res["status"] == "posted":
                return f"Count posted for {speak_bin(b)}. Difference of {res['variance']}.", calls
            return f"That's {abs(res['variance'])} {'more' if res['variance'] > 0 else 'less'} than the system. Sent to your supervisor for approval.", calls

        if _STOCK.search(low):
            b = extract_bin(text)
            if b and b in s.wh.bins:
                sku = s.wh.bins[b]["sku"]
            else:
                query = re.sub(r"\s+", " ", _FILLER.sub(" ", words_to_numbers(low))).strip(" ?.")
                res, _ = call("find_item", query=query or low)
                matches = res["matches"]
                if not matches:
                    return "I couldn't find that item. Try the product name, like rice or steel bottle.", calls
                if len(matches) > 1:
                    return "Did you mean " + " or ".join(x["name"] for x in matches[:3]) + "?", calls
                sku = matches[0]["sku"]
            res, _ = call("get_stock", sku=sku)
            where = " and ".join(f"{b['qty']} at {speak_bin(b['bin'])}" for b in res["bins"])
            low_note = " That's below the reorder point." if res["below_reorder_point"] else ""
            return f"{res['on_hand']} {res['name']}: {where}.{low_note}", calls

        return "I can give your next pick, confirm a pick, check stock, log a count or report an incident.", calls

    @staticmethod
    def _check_digits(text: str) -> str | None:
        norm = words_to_numbers(text)
        mm = re.search(r"check(?:\s*digits?)?\s*(?:is|are)?\s*(\d{2})\b", norm, re.I)
        return mm.group(1) if mm else None

    @staticmethod
    def _area(low: str) -> str | None:
        mm = re.search(r"\b(dock|aisle|gate|zone)\s+(\w+)", words_to_numbers(low))
        return f"{mm.group(1)} {mm.group(2).upper()}" if mm else None

    @staticmethod
    def _classify_incident(low: str, raw: str) -> dict:
        if re.search(r"injur|hurt|fell|fall|bleeding|cut my", low):
            t = "injury"
        elif re.search(r"spill|spilt|leak", low):
            t = "spill"
        elif "blocked" in low:
            t = "blocked_aisle"
        elif re.search(r"near miss|nearly (hit|ran|knocked)|almost (hit|ran|knocked)|close call", low):
            t = "near_miss"
        elif re.search(r"forklift|fault|not working|jam", low):
            t = "equipment_fault"
        else:
            t = "damaged_stock"
        sev = "high" if t in ("injury", "near_miss") or re.search(r"\b(big|major|serious|bad|huge)\b", low) else "medium"
        return {"type": t, "severity": sev, "description": raw.strip()[:200]}


def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
