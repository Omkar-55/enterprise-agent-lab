"""The "brain" behind the voice: an LLM with tools, or an offline rule-based stand-in.

Both brains call the exact same tools (app/tools.py), so the policy checks,
call summary and evals behave the same whichever one is running.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import date

from .data import DEMO_TODAY
from .normalize import extract_last4, extract_order_id
from .voicekit import prepare, third_party
from .session import CallSession, ToolCall, Turn
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .tools import TOOL_SCHEMAS, run_tool
from .guard import STUCK, STUCK_HI, checked  # noqa: F401

SYSTEM_PROMPT = f"""You are the phone support agent for ShopSphere, an online retailer in India.
You are speaking on a live voice call. The caller's words reach you through speech-to-text, so they may contain
recognition errors; your replies are read aloud by text-to-speech.

How to speak:
- One or two short sentences per turn, about 35 words at most. One question at a time.
- Plain spoken English. No lists, markdown, emoji, SKUs or internal codes.
- Say amounts like "1,899 rupees" and dates like "December 24".
- When you capture an order number, read the digits back once so the caller can correct you.

Rules (the tools also enforce these):
- Verify the caller with verify_customer (order number + last four digits of their phone) before sharing anything
  about an order. If verification fails, ask them to repeat both; never say which part was wrong.
- Before create_return_request, tell the caller the refund amount and get a clear yes. Set customer_confirmed=true
  only after that yes.
- Refunds above the auto-approval limit go to human review; tell the caller a specialist will confirm within 24 hours.
- For a delayed, damaged, wrong or missing item, offer to raise a support ticket, then do it.
- If the caller asks for a person, sounds very upset, or asks for something outside these tools, use transfer_to_human.
- Never make up order details, policies or timelines. If a tool returns an error, recover or apologise briefly.

Today's date is {DEMO_TODAY.isoformat()}."""

def take_turn(brain, session: CallSession, user_text: str) -> Turn:
    """Run one caller utterance through a brain and record timing for the call summary."""
    t0 = time.perf_counter()
    reply, calls = brain.respond(session, user_text)
    turn = Turn(user=user_text, agent=reply, tool_calls=calls, latency_ms=round((time.perf_counter() - t0) * 1000, 1))
    session.turns.append(turn)
    return turn


def _timed_tool(session, name: str, args: dict) -> ToolCall:
    t0 = time.perf_counter()
    result, is_err = run_tool(session, name, args)
    return ToolCall(name=name, args=args, result=result, is_error=is_err, ms=round((time.perf_counter() - t0) * 1000, 2))


# --------------------------------------------------------------------------------------
# LLM brain (OpenRouter / DeepSeek / any OpenAI-compatible server)
# --------------------------------------------------------------------------------------
class LLMBrain:
    """LLM + tool calling, with a hand-written loop so every tool call can be logged and gated."""

    name = "llm"
    MAX_STEPS = 6

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.tools = to_openai_tools(TOOL_SCHEMAS)

    def _create(self, messages: list):
        return self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": SYSTEM_PROMPT}, *messages],
            tools=self.tools,
            tool_choice="auto",
            temperature=0.2,
            max_tokens=400,  # voice replies are short; this also caps cost per turn
            extra_body=self.cfg.extra_body or None,
        )

    def respond(self, session: CallSession, user_text: str) -> tuple[str, list[ToolCall]]:
        messages: list = session.memory.setdefault("messages", [])
        messages.append({"role": "user", "content": user_text})
        calls: list[ToolCall] = []
        for _ in range(self.MAX_STEPS):
            msg = self._create(messages).choices[0].message
            # Append the message as returned (keeps provider fields such as reasoning_content).
            messages.append(msg.model_dump(exclude_none=True))
            if not msg.tool_calls:
                return checked((msg.content or "").strip() or "Sorry, could you say that again?", session, calls), calls
            for tc_req in msg.tool_calls:
                try:
                    args = json.loads(tc_req.function.arguments or "{}")
                    tc = _timed_tool(session, tc_req.function.name, args)
                except json.JSONDecodeError:
                    tc = ToolCall(tc_req.function.name, {}, {"error": "Arguments were not valid JSON."}, True, 0.0)
                calls.append(tc)
                messages.append({"role": "tool", "tool_call_id": tc_req.id, "content": json.dumps(tc.result)})
        return STUCK, calls


# --------------------------------------------------------------------------------------
# Offline brain: deterministic rules, no API key, same tools
# --------------------------------------------------------------------------------------
_YES = re.compile(r"\b(yes|yeah|yep|sure|ok|okay|go ahead|please do|do it|confirm|correct|haan|ha)\b", re.I)
_NO = re.compile(r"\b(no|nope|don't|do not|cancel|not now|nahi)\b", re.I)
_AMOUNT_DISPUTE = re.compile(r"\b(only \S*\d|paid more|charged more|that'?s (wrong|not right)|wrong amount|should be more|i paid \S*\d)", re.I)
_HUMAN = re.compile(r"\b(human|agent|person|representative|someone|manager|supervisor)\b", re.I)
_STATUS = re.compile(r"\b(where|status|track|tracking|deliver|delivery|when|arriv|late|delay|shipped|any update|an update|update on|news on|what happened to)", re.I)
_RETURN = re.compile(r"\b(return|refund|send (it )?back|money back|exchange)", re.I)
_PROBLEM = re.compile(r"\b(damag|broken|crack|chipped|leaking|torn|defect|not working|wrong (item|product|colou?r|size|model)|missing)", re.I)
_BYE = re.compile(r"\b(bye|that's all|that is all|nothing else|thank you|thanks)\b", re.I)


def _rupees(n: int) -> str:
    return f"{n:,} rupees"


def _spoken_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.strftime('%B')} {d.day}"


def _digits(oid: str) -> str:
    return " ".join(oid[2:])


class MockBrain:
    """A small state machine that walks the same flows as the LLM brain.

    It exists so the demo, tests and evals run end to end with no key and no network.
    It understands a narrow set of phrasings; the LLM handles the open-ended ones.
    """

    name = "mock"

    def respond(self, session: CallSession, text: str) -> tuple[str, list[ToolCall]]:
        text = prepare(text)
        m = session.memory
        calls: list[ToolCall] = []
        m["heard"] = (m.get("heard", "") + " " + text.lower())[-600:]

        def call(name, **args):
            tc = _timed_tool(session, name, args)
            calls.append(tc)
            return tc.result, tc.is_error

        if session.handoff_reason:
            return "You're being connected to a colleague now. Please stay on the line.", calls

        if _HUMAN.search(text):
            call("transfer_to_human", reason="Caller asked for a person")
            return "Sure, I'm transferring you to a colleague now, and I've passed on what we discussed.", calls

        if third_party(text) in ("family", "friend") and not session.verified_orders and not m.get("third_said"):
            m["third_said"] = True
            return ("I can only discuss an order with the account holder, after they confirm the phone number on the account. "
                    "If they can call us, I'll be glad to help them."), calls

        # 1. Pending yes/no questions
        awaiting = m.get("awaiting")
        if awaiting == "confirm_return" and _AMOUNT_DISPUTE.search(text):
            # "Only 1,899? I paid more than that": the caller disputes the refund read back, so don't create the return.
            m["awaiting"] = "offer_price_ticket"
            item = next((i for i in session.store.orders[m["order_id"]]["items"] if i["sku"] == m["return_sku"]), None)
            paid = f" The order shows {_rupees(item['price_inr'])} for the {item['name']}." if item else ""
            return (f"I haven't started the return.{paid} If you were charged more than that, I can raise a ticket for our "
                    "billing team to check. Shall I?"), calls
        if awaiting == "offer_price_ticket":
            m["awaiting"] = None
            if _YES.search(text) and not _NO.search(text):
                res, _ = call("raise_support_ticket", order_id=m["order_id"], category="payment_issue", priority="normal",
                              summary="Caller says they paid more than the refund amount shown for a return.")
                return f"I've raised it with the billing team. They'll update you within {res['sla_hours']} hours. Anything else?", calls
            return "Okay, I've left it as it is. Is there anything else I can help with?", calls
        if awaiting in {"confirm_return", "offer_return", "offer_ticket"}:
            if _YES.search(text) and not _NO.search(text):
                m["awaiting"] = None
                if awaiting == "confirm_return":
                    res, err = call("create_return_request", order_id=m["order_id"], sku=m["return_sku"],
                                    reason=m.get("return_reason", "Customer requested return"), customer_confirmed=True)
                    if err:
                        return "Sorry, I couldn't create the return just now. Let me transfer you to a colleague.", calls
                    if res["status"] == "pending_review":
                        return (f"Done. Your return request is {res['return_id'].replace('-', ' ')}. A specialist will confirm "
                                f"the refund of {_rupees(res['refund_inr'])} within 24 hours. Anything else?"), calls
                    return (f"Done. Your return is approved and the courier will pick it up on {_spoken_date(res['pickup_date'])}. "
                            f"The refund of {_rupees(res['refund_inr'])} goes to your original payment method. Anything else?"), calls
                if awaiting == "offer_return":
                    m["intent"] = "return"
                if awaiting == "offer_ticket":
                    res, _ = call("raise_support_ticket", order_id=m["order_id"], category="delivery_delay", priority="high",
                                  summary="Caller reports delayed delivery; courier shows hold at hub.")
                    return (f"I've raised a priority ticket with the courier team. They'll update you within "
                            f"{res['sla_hours']} hours. Anything else?"), calls
            elif _NO.search(text):
                m["awaiting"] = None
                return "No problem, I won't go ahead with that. Is there anything else I can help with?", calls

        # 2. Pick up intent and identifiers from this utterance
        oid = extract_order_id(text, allow_bare=m.get("awaiting") == "order_id" or not m.get("order_id"))
        if oid:
            if oid != m.get("order_id"):
                m.pop("return_sku", None)
            m["order_id"] = oid
        last4 = extract_last4(text, exclude=m.get("order_id"))
        if last4 and (m.get("awaiting") == "last4" or oid or re.search(r"\b(phone|mobile|last four|last 4|number ends|ends (in|with)|ending|last digits)\b", text.lower())):
            m["last4"] = last4
        if _PROBLEM.search(text):
            m["intent"] = "problem"
            m["problem_text"] = text
        elif _RETURN.search(text):
            m["intent"] = "return"
            # keep the caller's words but drop digits so no order or phone numbers land in the reason field
            m["return_reason"] = re.sub(r"\s+", " ", re.sub(r"\d", "", text)).strip()[:120] or "Customer requested return"
        elif _STATUS.search(text):
            m["intent"] = "status"

        if not m.get("intent"):
            if _BYE.search(text):
                session.ended = True
                return "Thanks for calling ShopSphere. Have a good day!", calls
            if m.get("awaiting") == "which_item":
                m["intent"] = "return"
            elif m.get("order_id") and m.get("last4") and m["order_id"] not in session.verified_orders:
                res, _ = call("verify_customer", order_id=m["order_id"], phone_last4=m["last4"])
                if res.get("verified"):
                    return (f"Thanks {res['customer_first_name']}, you're verified. What would you like to do with order "
                            f"{_digits(m['order_id'])}: check where it is, return something, or report a problem?"), calls
                m.pop("last4", None)
                m["awaiting"] = "last4"
                return "Sorry, those details didn't match. Could you repeat the last four digits of the phone on the account?", calls
            else:
                return "I can check an order, start a return, or report a problem with a delivery. What would you like to do?", calls

        # 3. Make sure we know who we're talking to
        if not m.get("order_id"):
            m["awaiting"] = "order_id"
            return "Sure, I can help. What's your order number? It starts with O D.", calls
        if m["order_id"] not in session.verified_orders:
            if not m.get("last4"):
                m["awaiting"] = "last4"
                return f"Thanks, that's order {_digits(m['order_id'])}. And the last four digits of the phone number on the account?", calls
            res, _ = call("verify_customer", order_id=m["order_id"], phone_last4=m["last4"])
            if not res.get("verified"):
                m.pop("last4", None)
                if res.get("locked"):
                    call("transfer_to_human", reason="Verification failed three times")
                    return "I wasn't able to verify those details, so I'm transferring you to a colleague who can help.", calls
                m["awaiting"] = "last4"
                return "Sorry, those details didn't match. Could you repeat your order number and the last four digits of your phone?", calls
            m["awaiting"] = None
            greet = f"Thanks {res['customer_first_name']}, you're verified. "
        else:
            greet = ""

        # 4. Do the job
        intent = m["intent"]
        order, _ = call("get_order_status", order_id=m["order_id"])
        if intent == "status":
            m["intent"] = None
            st = order["status"]
            if st == "delivered":
                return greet + f"Your order was delivered on {_spoken_date(order['delivered_on'])}. Anything else I can help with?", calls
            if st == "delayed":
                m["awaiting"] = "offer_ticket"
                return greet + (f"I'm sorry, it's delayed. The latest update says: {order['last_scan']}. The new estimate is "
                                f"{_spoken_date(order['eta'])}. Would you like me to raise a priority ticket with the courier?"), calls
            return greet + (f"It's on the way with {order['courier']}. The latest scan says: {order['last_scan']}. It should arrive by "
                            f"{_spoken_date(order['eta'])}. Anything else?"), calls

        # return and problem flows need an item
        items = order["items"]
        sku = m.get("return_sku")
        if not sku:
            lowered = m["heard"]
            match = [i for i in items if any(w in lowered for w in i["name"].split() if len(w) > 3)]
            if len(items) == 1:
                sku = items[0]["sku"]
            elif len(match) == 1:
                sku = match[0]["sku"]
            else:
                m["awaiting"] = "which_item"
                names = " or the ".join(i["name"] for i in items)
                return greet + f"Which item is this about, the {names}?", calls
            m["return_sku"] = sku
        item = next(i for i in items if i["sku"] == sku)

        if intent == "problem":
            m["intent"] = None
            low = m.get("problem_text", "").lower()
            cat = "wrong_item" if "wrong" in low else "missing_item" if "missing" in low else "damaged_item"
            res, err = call("raise_support_ticket", order_id=m["order_id"], category=cat, priority="high",
                            summary=f"Caller reports {cat.replace('_', ' ')} for {item['name']}.")
            if err:
                return "Sorry, I couldn't log that. Let me transfer you to a colleague.", calls
            m["awaiting"] = "offer_return"
            m["return_reason"] = f"{cat.replace('_', ' ')} reported on call"
            return greet + (f"I'm sorry about the {item['name']}. I've logged it as ticket {res['ticket_id'].replace('-', ' ')} "
                            f"with high priority. Would you also like me to start a return?"), calls

        # intent == return
        m["intent"] = None
        elig, _ = call("check_return_eligibility", order_id=m["order_id"], sku=sku)
        if not elig.get("eligible"):
            m.pop("return_sku", None)
            reason = re.sub(r"\d{4}-\d{2}-\d{2}", lambda d: _spoken_date(d.group(0)), elig["reason"])
            return greet + f"I'm afraid the {item['name']} can't be returned. {reason} Is there anything else?", calls
        m["awaiting"] = "confirm_return"
        review = " A specialist will need to approve it, since it's a higher value refund." if elig["needs_human_review"] else ""
        return greet + (f"The {item['name']} is eligible. You'd get {_rupees(elig['refund_inr'])} back to your original "
                        f"payment method.{review} Shall I go ahead with the return?"), calls


def make_brain(mode: str | None = None):
    """mode: 'llm', 'mock', or 'auto' (LLM if a provider key is configured, else mock)."""
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
