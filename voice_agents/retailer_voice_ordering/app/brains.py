"""LLM brain and offline brain for the shop ordering line. Both use the same tools."""

from __future__ import annotations

import json
import math
import os
import re
import time

from .data import CATALOG
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .parse import apply_self_correction, is_ambiguous, match_item, parse_segment, split_items
from .session import OrderCall, ToolCall, Turn
from .tools import TOOL_SCHEMAS, run_tool
from .guard import STUCK, STUCK_HI, checked  # noqa: F401

SYSTEM = """You take phone orders for {distributor}, an FMCG distributor in India, from shop owners (kirana stores).
You're talking to {owner} of {shop}. Their words come through speech-to-text and often mix English and Hindi
(peti = case, chai patti = tea, namak = salt, atta = flour, tel = oil, do = 2, paanch = 5, das = 10).

How to work:
- Orders are in cases. If they say packets or pieces, convert to cases (round up) and say so.
- Use search_catalog for every item. If two products are equally likely, ask which one; don't guess.
- After changes, use view_cart and read back the lines and the total in one or two sentences, mention any
  back-order, free cases or discount the cart shows, then ask "Shall I place it?".
- place_order only after a clear yes, with confirmed=true. If it's refused for credit, give the numbers and
  offer to reduce the order; never promise credit extensions or discounts the cart doesn't show.
- A complaint (late, short or damaged delivery) or a request for a person: request_callback with team order_desk,
  apologise once, and offer to carry on with the order. A demand for a better price: tell them the published
  schemes, request_callback with team sales, and don't change any price.
- Speak briefly (under 40 words), amounts as "12,340 rupees", no SKUs or lists. Reply in the owner's language mix."""

_YES = re.compile(r"\b(yes|yeah|haan|ha|ok|okay|theek hai|thik hai|place it|confirm|go ahead|done|kar do|bhej do)\b", re.I)
_NO = re.compile(r"\b(no|nahi|cancel|wait|ruko|not yet)\b", re.I)
_REPEAT = re.compile(r"\b(same as last|last order|repeat|pichhli baar|pichla order|same order)\b", re.I)
_REMOVE = re.compile(r"\b(remove|hatao|hata do|delete|drop|no more)\b", re.I)
_CHANGE = re.compile(r"\b(make it|change|instead|badal)\b", re.I)
_READ = re.compile(r"\b(read back|what'?s in|cart|total|kitna hua|how much)\b", re.I)
_COMPLAINT = re.compile(r"\b(late again|came late|always late|fed up|complain\w*|damaged|short delivery|missing|"
                        r"short supply|kam aaya|der se|manager|real person|insaan)\b", re.I)
_DISCOUNT = re.compile(r"\b(discount|mehenga|mehnga|rate kam|kam karo|cheaper|better (price|rate)|too expensive)\b", re.I)
_CANCEL_ALL = re.compile(r"\b(cancel|nahi chahiye|kuch nahi|forget it|rehne do|chhodo)\b", re.I)
_DONE = re.compile(r"\b(that'?s all|that is all|bas|itna hi|place the order|order kar do|finish)\b", re.I)


def take_turn(brain, s: OrderCall, text: str) -> Turn:
    t0 = time.perf_counter()
    reply, calls = brain.respond(s, text)
    turn = Turn(text, reply, calls, round((time.perf_counter() - t0) * 1000, 1))
    s.turns.append(turn)
    return turn


def _timed(s, name, args) -> ToolCall:
    t0 = time.perf_counter()
    res, err = run_tool(s, name, args)
    return ToolCall(name, args, res, err, round((time.perf_counter() - t0) * 1000, 2))


def _rs(n: int) -> str:
    return f"{n:,} rupees"


def readback(cart: dict) -> str:
    """Speakable summary of a priced cart."""
    parts = []
    for l in cart["lines"]:
        name = l["name"].split(" ", 1)[1] if " " in l["name"] else l["name"]
        part = f"{l['cases']} {'case' if l['cases'] == 1 else 'cases'} {name}"
        if l["backorder"]:
            part += f" ({l['ships_now']} now, {l['backorder']} back-ordered)"
        if l["free_cases"]:
            part += f" plus {l['free_cases']} free"
        parts.append(part)
    text = ", ".join(parts) + f". Total {_rs(cart['total'])}"
    if cart["discount"]:
        text += f" after a {_rs(cart['discount'])} discount"
    return text + "."


class LLMBrain:
    name = "llm"
    MAX_STEPS = 8

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.tools = to_openai_tools(TOOL_SCHEMAS)

    def respond(self, s: OrderCall, text: str) -> tuple[str, list[ToolCall]]:
        r = s.retailer
        system = SYSTEM.format(distributor=CATALOG["distributor"], owner=r["owner"], shop=r["shop"])
        msgs = s.memory.setdefault("messages", [{"role": "assistant", "content": s.greeting()}])
        msgs.append({"role": "user", "content": text})
        calls: list[ToolCall] = []
        for _ in range(self.MAX_STEPS):
            msg = self.client.chat.completions.create(
                model=self.model, messages=[{"role": "system", "content": system}, *msgs], tools=self.tools,
                tool_choice="auto", temperature=0.2, max_tokens=400, extra_body=self.cfg.extra_body or None,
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
    """Rule-based stand-in: parses items, asks on ambiguity, reads back, confirms. English and common Hindi."""

    name = "mock"

    def respond(self, s: OrderCall, text: str) -> tuple[str, list[ToolCall]]:
        m, calls = s.memory, []

        def call(name, **args):
            tc = _timed(s, name, args)
            calls.append(tc)
            return tc.result, tc.is_error

        def ask_confirm(cart: dict, prefix: str = "") -> tuple[str, list]:
            m["awaiting"] = "confirm"
            notes = []
            if cart["credit_hold"]:
                notes.append("Your account is on credit hold, so I can't place new orders; I can connect you to accounts.")
            elif not cart["within_credit"]:
                notes.append(f"That's over your available credit of {_rs(cart['credit_headroom'])}; you may want to reduce it.")
            if cart["below_minimum"]:
                notes.append(f"The minimum order is {_rs(CATALOG['min_order_inr'])}.")
            tail = " ".join(notes) or "Anything else, or shall I place it?"
            return f"{prefix}{readback(cart)} {tail}".strip(), calls

        text = apply_self_correction(text)
        low = text.lower()
        if s.placed:
            return f"Your order {s.placed['order_id']} is placed. Anything else?", calls

        # pending product clarification: "the premium one" / "gold"
        if m.get("awaiting") == "which_item":
            opts = m["options"]
            pick = next((o for o in opts if any(w in low for w in o["name"].lower().split() if len(w) > 3)), None)
            if re.search(r"\b(first|pehla)\b", low):
                pick = opts[0]
            if re.search(r"\b(second|doosra|dusra)\b", low):
                pick = opts[1]
            if pick:
                m["awaiting"] = None
                cur = s.cart.get(pick["sku"], 0)
                cart, _ = call("set_cart_line", sku=pick["sku"], cases=cur + m.pop("pending_qty"))
                return ask_confirm(cart, "Got it. ")
            return f"Sorry, which one: {opts[0]['name']} or {opts[1]['name']}?", calls

        if _COMPLAINT.search(low):
            res, _ = call("request_callback", reason=text[:200], team="order_desk")
            tail = " Shall I go ahead with your order meanwhile?" if s.cart else " Would you like to place an order meanwhile?"
            return (f"I'm sorry about that. I've asked the order desk to call you back within 2 working hours to sort it out.{tail}"), calls
        if _DISCOUNT.search(low):
            res, _ = call("request_callback", reason=("Pricing request: " + text)[:200], team="sales")
            offers = "; ".join(x["text"] for x in CATALOG["schemes"])
            m["awaiting"] = "confirm" if s.cart else m.get("awaiting")
            tail = " Shall I place the order at today's price?" if s.cart else ""
            return (f"I can't change prices on this line. Today's offers are: {offers}. "
                    f"I've asked our sales team to call you about pricing.{tail}"), calls
        if _CANCEL_ALL.search(low) and not any(x["score"] >= 0.7 for x in match_item(re.sub(_CANCEL_ALL, " ", low), s.books.items)):
            for sku in list(s.cart):
                call("set_cart_line", sku=sku, cases=0)
            s.ended = True
            return "Okay, I've cancelled it. Nothing is ordered. Call us whenever you need anything.", calls

        if _REPEAT.search(low):
            cart, _ = call("repeat_last_order")
            return ask_confirm(cart, "Same as last time: ")

        if m.get("awaiting") == "confirm" and (_YES.search(low) or _DONE.search(low)) and not _NO.search(low) \
                and not any(parse_segment(seg) for seg in split_items(text)):
            res, err = call("place_order", confirmed=True)
            if err:
                e = res["error"]
                if "credit hold" in e:
                    return "Your account is on credit hold, so I can't place this. I can connect you to our accounts team.", calls
                if "exceeds available credit" in e:
                    head = s.retailer["credit_limit"] - s.retailer["outstanding"]
                    return f"That's more than your available credit of {_rs(head)}. Which item should I reduce?", calls
                if "minimum" in e:
                    return f"That's below our minimum order of {_rs(CATALOG['min_order_inr'])}. Would you like to add something?", calls
                return "Sorry, I couldn't place that. Let me have the order desk call you back.", calls
            s.ended = True
            extra = " Back-ordered items follow within 3 days." if any(l["backorder"] for l in res["lines"]) else ""
            return (f"Done. Order {res['order_id'].replace('-', ' ')} for {_rs(res['total'])} will be delivered "
                    f"{res['delivery'].split(';')[0]}.{extra} Thank you!"), calls

        if _REMOVE.search(low):
            target = re.sub(_REMOVE, " ", low)
            matches = [x for x in match_item(target, s.books.items) if x["sku"] in s.cart]
            if matches:
                cart, _ = call("set_cart_line", sku=matches[0]["sku"], cases=0)
                return ask_confirm(cart, f"Removed {matches[0]['name']}. ")
            return "Which item should I remove?", calls

        if _READ.search(low) and not any(parse_segment(seg) for seg in split_items(text)):
            cart, _ = call("view_cart")
            if not cart["lines"]:
                return "Your cart is empty. What would you like?", calls
            return ask_confirm(cart)

        added, notes = [], []
        replace = bool(_CHANGE.search(low))
        for seg in split_items(text):
            item = parse_segment(seg)
            if not item:
                continue
            res, _ = call("search_catalog", query=item["phrase"] or seg)
            matches = res["matches"]
            if not matches:
                notes.append(f"I couldn't find '{item['phrase']}'")
                continue
            if is_ambiguous(matches):
                m.update(awaiting="which_item", options=matches[:2], pending_qty=self._cases(item, s, matches[0]["sku"], notes))
                return (f"Just to check, {matches[0]['name']} or {matches[1]['name']}?"), calls
            sku = matches[0]["sku"]
            cases = self._cases(item, s, sku, notes)
            new_qty = cases if replace else s.cart.get(sku, 0) + cases
            call("set_cart_line", sku=sku, cases=new_qty)
            added.append(sku)
        if added:
            cart, _ = call("view_cart")
            prefix = (" ".join(notes) + ". ") if notes else ""
            return ask_confirm(cart, prefix)
        if notes:
            return " ".join(notes) + ". Could you say the product name differently?", calls
        if _DONE.search(low) and s.cart:
            cart, _ = call("view_cart")
            return ask_confirm(cart)
        return "Tell me the item and how many cases, like 'ten cases of premium tea'.", calls

    @staticmethod
    def _cases(item: dict, s: OrderCall, sku: str, notes: list) -> int:
        if item["unit"] == "case":
            return item["qty"]
        per = s.books.items[sku]["case_units"]
        cases = max(1, math.ceil(item["qty"] / per))
        notes.append(f"{item['qty']} packets rounds up to {cases} {'case' if cases == 1 else 'cases'} of {per}")
        return cases


def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
