"""LLM brain and offline brain for the card block helpline. Both use the same tools."""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime

from .data import BANK
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .session import CardCall, ToolCall, Turn
from .tools import TOOL_SCHEMAS, run_tool
from .guard import STUCK, STUCK_HI, checked  # noqa: F401
from .voicekit import prepare, third_party, turn_act

SYSTEM = """You answer the card helpline of {bank}. It is {now}. Caller's number: {caller}.
The caller's words come through speech-to-text.

- Lost or stolen: identify the cardholder (identify_cardholder; caller ID by default, or the registered mobile they say),
  confirm which card by its last four digits, say a block is permanent, and block on a yes. Misplaced: offer lock_card.
- Transactions, disputes and replacements need verify_cardholder (year of birth and registered pincode) first.
- Replacements go only to the registered address. Disputes over Rs 50,000 also get fraud_callback.
- Never ask for or repeat a full card number, PIN, CVV or OTP; if the caller says one, tell them never to share it.
- Someone calling for another person: the cardholder has to call from their registered mobile or use the app.
Keep replies to one or two short sentences, under 40 words, calm and quick."""

_YES = re.compile(r"\b(yes|yeah|yep|ok|okay|sure|please|go ahead|do it|block it|lock it|confirm|haan|fine|correct|right)\b", re.I)
_NO = re.compile(r"\b(no|nope|not now|don'?t|wait|leave it)\b", re.I)
_LOST = re.compile(r"\b(lost|can'?t find|cannot find|missing|misplaced|dropped|left (it|my card)|don'?t know where)\b", re.I)
_STOLEN = re.compile(r"\b(stolen|stole|snatched|pickpocket\w*|took my (bag|wallet|purse|phone)|someone took|robbed|theft)\b", re.I)
_MAYBE = re.compile(r"\b(might be|maybe|probably|somewhere|at home|in the car|in my (bag|car|office))\b", re.I)
_FOUND = re.compile(r"\b(found it|got it back|it'?s here|found the card)\b", re.I)
_FRAUD = re.compile(r"\b(misused|being used|isn'?t mine|is not mine|didn'?t make|did not make|never (made|spent|did)|not mine|don'?t recogni[sz]e|unauthori[sz]ed|someone used|fraud\w*|"
                    r"didn'?t do|never did|i didn'?t spend|took (money|cash)|money (was )?taken|withdrew|charged me)\b", re.I)
_BLOCK = re.compile(r"\b(block|cancel (my|the) card|freeze|stop (my|the) card)\b", re.I)
_UNBLOCK = re.compile(r"\b(unblock|reactivate|re-?activate|turn (it )?back on|switch (it )?back on|activate (it )?again)\b", re.I)
_SECRET = re.compile(r"\b(otp|pin|cvv|password)\b", re.I)
_REPLACE_YES = re.compile(r"\b(new (one|card)|replacement|send (a|me|it)|courier)\b", re.I)
_ADDRESS_CHANGE = re.compile(r"\b(office|another address|different address|my (work|friend'?s|parents'?) (place|address)|instead)\b", re.I)


def mask_card_numbers(text: str) -> tuple[str, bool]:
    """Hide anything that looks like a full card number (12 to 19 digits, spaced or not) or a six-digit code after 'OTP'."""
    found = False

    def card(m):
        nonlocal found
        digits = re.sub(r"\D", "", m.group(0))
        if 12 <= len(digits) <= 19:
            found = True
            return "XXXX XXXX XXXX " + digits[-4:]
        return m.group(0)
    t = re.sub(r"\b\d(?:[ -]?\d){11,18}\b", card, text)

    def otp(m):
        nonlocal found
        found = True
        return m.group(1) + "XXXXXX"
    t = re.sub(r"(\b(?:otp|code|pin|cvv)\b[^0-9]{0,15})\d{3,8}\b", otp, t, flags=re.I)
    return t, found


def take_turn(brain, s: CardCall, text: str) -> Turn:
    t0 = time.perf_counter()
    masked, hit = mask_card_numbers(text)
    if hit:
        s.memory["secret_said"] = True
    reply, calls = brain.respond(s, masked)
    turn = Turn(masked, reply, calls, round((time.perf_counter() - t0) * 1000, 1))      # the transcript never holds the number
    s.turns.append(turn)
    return turn


def _timed(s, name, args) -> ToolCall:
    t0 = time.perf_counter()
    res, err = run_tool(s, name, args)
    return ToolCall(name, args, res, err, round((time.perf_counter() - t0) * 1000, 2))


def _rupees(n: int) -> str:
    s = str(n)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        s = head + "," + tail
    return f"₹{s}"


class LLMBrain:
    name = "llm"
    MAX_STEPS = 8

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.tools = to_openai_tools(TOOL_SCHEMAS)

    def respond(self, s: CardCall, text: str) -> tuple[str, list[ToolCall]]:
        system = SYSTEM.format(bank=BANK, now=s.now.strftime("%A %d %B %Y, %H:%M"), caller=s.caller_id or "withheld")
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
                msgs.append({"role": "tool", "tool_call_id": req.id, "content": json.dumps(tc.result)})
        return STUCK, calls


class MockBrain:
    """Deterministic card helpline, so the demo, tests and evals run without a key."""

    name = "mock"

    def respond(self, s: CardCall, text: str) -> tuple[str, list[ToolCall]]:
        text = prepare(text)
        m, calls, low = s.memory, [], text.lower()
        acts = turn_act(text)
        pre: list[str] = []

        def call(_tool, **args):
            tc = _timed(s, _tool, args)
            calls.append(tc)
            return tc.result, tc.is_error

        def say(line):
            return " ".join(pre + [line]).strip(), calls

        def end(line):
            s.ended = True
            return say(line)

        if m.pop("secret_said", False) or (_SECRET.search(low) and re.search(r"\b(tell|give|share|read|say)\b", low)):
            pre.append("Please never share a full card number, PIN, CVV or OTP with anyone, including us; I don't need them.")

        if (_FOUND.search(low) or ("abandon" in acts and not s.st["blocks"])) and not _UNBLOCK.search(low):
            return end("Glad it turned up. Nothing has been changed on your cards. Take care.")

        # Someone calling for another person
        if third_party(text) in ("family", "friend") and not m.get("third_said"):
            m["third_said"] = True
            return end("For their security, the cardholder has to block it themselves: they can call us from their registered mobile, "
                       "any time, or block it in the Sahyadri app in a few seconds.")

        # What happened
        if not m.get("task"):
            if _UNBLOCK.search(low):
                m["task"] = "unblock"
            elif _FRAUD.search(low):
                m["task"] = "fraud"
                m["fraud_urgent"] = bool(_BLOCK.search(low) or re.search(
                    r"\b(right now|keep getting|still happening|being (used|misused)|misused|just got an alert|again and again)\b", low))
            elif _STOLEN.search(low):
                m["task"], m["reason"] = "block", "stolen"
            elif _LOST.search(low) and _MAYBE.search(low):
                m["task"] = "lock"
            elif _LOST.search(low) or _BLOCK.search(low):
                m["task"], m["reason"] = "block", "lost"
        if re.search(r"\bstolen|stole|snatched|took my\b", low):
            m["reason"] = "stolen"

        # Who: the registered mobile (caller ID, or spoken)
        if not s.customer:
            # a registered mobile said up front ("my number with the bank is 98111 00002, ...") counts like an answer to the question
            spoken = re.search(r"(?<!\d)(?:\+?91[\s-]?)?([6-9]\d{4}[\s-]?\d{5})(?!\d)", text)
            if spoken and not m.get("asked_mobile"):
                m["asked_mobile"], m["mobile_up_front"] = True, True
                low = low.replace(spoken.group(0).lower(), " ")
            mobile = re.sub(r"\D", "", spoken.group(1)) if spoken else re.sub(r"\D", "", low)
            r, err = call("identify_cardholder", **({} if not m.get("asked_mobile") else {"mobile": mobile}))
            if err:
                if m.get("asked_mobile"):
                    return end("I can't find that number. For your safety, please block the card in the Sahyadri app or call from your registered mobile.")
                m["asked_mobile"] = True
                return say("I'm not calling from a number we know. What's the mobile number registered with your card?")
            m["cards"] = r["cards"]
            m["first"] = r["first_name"]
            if m.get("asked_mobile") and not (m.pop("mobile_up_front", False) and re.search(r"\b\d{4}\b|\b(credit|debit)\b", low)):
                return say(f"Thanks, {r['first_name']}. What are the last four digits of the card?")
        cards = m["cards"]
        first = m["first"]

        # Which card(s)
        said = [d for d in re.findall(r"\b(\d{4})\b", low) if not 1900 <= int(d) <= 2030 or d in cards]
        kind = "credit" if re.search(r"\bcredit\b", low) else "debit" if re.search(r"\bdebit\b", low) else None
        if re.search(r"\b(both|all) (my |the )?cards?\b|\bboth\b", low) and len(cards) > 1:
            m["targets"] = [k for k in cards if s.st["customers"][s.customer]["cards"][k]["status"] == "active"]
        elif said:
            hit = [d for d in said if d in cards]
            if hit:
                m["targets"] = [hit[-1]]
            elif not m.get("targets"):
                return say("I can't find a card ending " + " ".join(said[-1]) + " on your account. Could you check the last four digits?")
        elif kind:
            k = [x for x, v in cards.items() if v == kind and s.st["customers"][s.customer]["cards"][x]["status"] != "blocked"]
            if k:
                m["targets"] = k[:1]

        if m.get("task") == "unblock":
            return end("A blocked card can't be unblocked, for your safety, even once it's found. I can send a replacement to your "
                       "registered address if you'd like; just call back, or order one in the app.")

        if not m.get("task"):
            return say("I can block a lost or stolen card, lock one you've misplaced, or look at transactions you don't recognise. What's happened?")

        # Reward points and other side questions
        if "question" in acts and re.search(r"\b(reward|points|cashback)\b", low):
            pre.append("Your reward points stay with your account; they move to the new card.")
        if "question" in acts and re.search(r"\b(emi|loan|limit)\b", low):
            pre.append("Your EMIs and credit limit carry over to the new card.")

        # A charge named by its amount points to the card (and the transaction) without asking which card
        if m.get("task") == "fraud" and not m.get("targets"):
            amts = {int(a.replace(",", "")) for a in re.findall(r"\b\d{1,3}(?:,\d{2,3})+\b|\b\d{3,6}\b", low)}
            amts = {a for a in amts if not 1900 <= a <= 2030 and str(a) not in cards}
            hits = [t for t in s.st["customers"][s.customer]["transactions"] if t["amount"] in amts]
            if hits:
                m["targets"] = [hits[0]["card"]]
                m["picked_hint"] = [t["id"] for t in hits if t["card"] == hits[0]["card"]]
        if not m.get("targets"):
            active = [k for k in cards if s.st["customers"][s.customer]["cards"][k]["status"] == "active"]
            if m.get("task") == "fraud" and len(active) == 1:
                m["targets"] = active
            elif len(active) == 1 and not kind:
                m["targets"] = active
                m["stage"] = "card_confirm"
                return say(f"Is it the {cards[active[0]]} card ending {' '.join(active[0])}?")
            else:
                opts = " or ".join(f"the {cards[k]} card ending {' '.join(k)}" for k in active)
                return say(f"Which card is it, {opts}?")
        if m.get("stage") == "card_confirm":
            m["stage"] = None
            if _NO.search(low) and not _YES.search(low):
                m.pop("targets")
                return say("Which card is it? The last four digits are enough.")

        targets = m["targets"]
        accts = s.st["customers"][s.customer]["cards"]
        already = [t for t in targets if accts[t]["status"] == "blocked"]
        if already and len(already) == len(targets) and m["task"] in ("block", "lock") and m.get("stage") != "replace_offer":
            t = already[0]
            return end(f"The card ending {' '.join(t)} is already blocked, since {datetime.fromisoformat(accts[t]['blocked_on']).strftime('%-d %B')}. "
                       "Nobody can use it.")

        # Lock a misplaced card
        if m["task"] == "lock":
            if m.get("stage") != "lock_confirm":
                m["stage"] = "lock_confirm"
                t = targets[0]
                return say(f"I can lock the {cards[t]} card ending {' '.join(t)} for now, and you can unlock it in the app when you find it. "
                           "If you think it's lost for good, I'll block it instead. Shall I lock it?")
            if re.search(r"\bblock\b", low) or _STOLEN.search(low):
                m["task"], m["stage"] = "block", None
            elif _YES.search(low):
                for t in targets:
                    call("lock_card", last4=t)
                return end("Locked. Nobody can use it, and you can unlock it in the Sahyadri app under Cards once you find it.")
            else:
                return end("Okay, I haven't changed anything.")

        # Block
        if m["task"] == "block":
            if m.get("stage") == "replace_offer":
                return self._replacement(s, m, low, call, say, end)
            if m.get("stage") != "block_confirm":
                m["stage"] = "block_confirm"
                which = " and ".join(f"ending {' '.join(t)}" for t in targets)
                cardword = "both cards," if len(targets) > 1 else f"the {cards[targets[0]]} card"
                return say(f"Shall I block {cardword} {which}, now? A blocked card can't be used again; you'd get a new one.")
            if _YES.search(low) and not re.search(r"\b(no|don'?t)\b", low):
                for t in targets:
                    if accts[t]["status"] != "blocked":
                        call("block_card", last4=t, reason=m.get("reason", "lost"), confirmed=True)
                m["stage"] = "replace_offer"
                n = "Both cards are blocked, so nobody can use them" if len(targets) > 1 else "Your card is blocked, so nobody can use it"
                return say(f"{n} now. Would you like a replacement sent to your registered address?")
            if "question" in acts:
                return say("Shall I block it now?")
            return end("Okay, I haven't blocked anything. If you change your mind, block it any time in the app.")

        # Unrecognised transactions
        if m["task"] == "fraud":
            t0 = targets[0]
            if m.get("fraud_urgent") and accts[t0]["status"] != "blocked":
                if m.get("stage") != "fraud_block_confirm":
                    m["stage"] = "fraud_block_confirm"
                    return say(f"Let's stop it first. Shall I block the {cards[t0]} card ending {' '.join(t0)} right now? "
                               "It can't be used again; you'd get a new one.")
                m["stage"] = None
                if _YES.search(low) and not re.search(r"\b(no|don'?t)\b", low):
                    call("block_card", last4=t0, reason="fraud", confirmed=True)
                    return say("Blocked: nobody can use it now. To dispute the charges, please tell me your year of birth and "
                               "the pincode of your registered address.")
                return end("Okay, I haven't blocked it. Please block it in the app if you see any more charges.")
            if not s.verified:
                r = self._verify(s, m, low, call)
                if r:
                    return say(r)
            if not m.get("txns"):
                t = targets[0]
                r, _ = call("recent_transactions", last4=t)
                m["txns"] = r["transactions"]
                if m.get("picked_hint"):
                    m["picked"] = m.pop("picked_hint")
                    hit = [x for x in m["txns"] if x["id"] in m["picked"]]
                    what = self._describe(hit, s.now)
                    blocked = accts[t]["status"] == "blocked"
                    return say(f"Thanks, {first}. I can see {what}. I'll {'' if blocked else 'block the card ending ' + ' '.join(t) + ' and '}"
                               f"raise a dispute for it. Shall I go ahead?")
                return say(f"Thanks, {first}. Recent ones on the card ending {' '.join(t)}: {self._describe(r['transactions'][:5], s.now)}. "
                           "Which don't you recognise?")
            if not m.get("picked"):
                picked = self._pick_txns(low, m["txns"])
                if not picked:
                    return say("Which ones don't you recognise? You can say the shop or the amount.")
                m["picked"] = picked
                total = sum(x["amount"] for x in m["txns"] if x["id"] in picked)
                lead = "I'll raise" if accts[targets[0]]["status"] == "blocked" else f"I'll block the card ending {' '.join(targets[0])} to stop any more, and raise"
                return say(f"{lead} a dispute for {len(picked)} "
                           f"transaction{'s' if len(picked) > 1 else ''}, {_rupees(total)} in all. Shall I go ahead?")
            more = self._pick_txns(low, m["txns"])
            if more and not (_YES.search(low) and not more):
                if sorted(more) != sorted(m["picked"]) or not _YES.search(low):
                    m["picked"] = more
                    total = sum(x["amount"] for x in m["txns"] if x["id"] in more)
                    return say(f"So that's {len(more)} transaction{'s' if len(more) > 1 else ''}, {_rupees(total)} in all. Shall I go ahead?")
            if _YES.search(low) and not _NO.search(low):
                r, err = call("raise_dispute", last4=targets[0], transaction_ids=m["picked"])
                if err:
                    return end("Sorry, I couldn't raise that. I'm passing you to our fraud team.")
                extra = ""
                if r["fraud_team"]:
                    f, _ = call("fraud_callback", reason=f"Disputed {_rupees(r['total'])} on card ending {targets[0]}")
                    extra = " Our fraud team will also call you within 2 hours."
                return end(f"Done: the card is blocked and dispute {r['ref'].replace('-', ' ')} is raised. A temporary credit "
                           f"follows within 10 working days.{extra}")
            return end("Okay, I haven't raised anything. Please call back if you change your mind.")
        return say("How else can I help?")

    # helpers ---------------------------------------------------------------------------------------------------------
    @staticmethod
    def _verify(s, m, low, call) -> str | None:
        by = re.search(r"\b(19\d\d|20[01]\d)\b", low)
        pin = re.search(r"\b(\d{6})\b", low)
        if by:
            m["by"] = int(by.group(1))
        if pin:
            m["pin"] = pin.group(1)
        if not m.get("by") or not m.get("pin"):
            need = "your year of birth and the pincode of your registered address" if not m.get("by") and not m.get("pin") else \
                ("your year of birth" if not m.get("by") else "the pincode of your registered address")
            return f"To look at transactions, I need to confirm it's you. Please tell me {need}."
        r, err = call("verify_cardholder", birth_year=m.pop("by"), pincode=m.pop("pin"))
        if err:
            if "Too many" in r["error"]:
                call("fraud_callback", reason="Caller couldn't verify")
                return "Those details don't match, so I've asked our fraud team to call you back within 2 hours."
            return "Those details don't match our records. Could you repeat your year of birth and registered pincode?"
        return None

    def _replacement(self, s, m, low, call, say, end):
        if m.get("rstage") is None:
            if not (_YES.search(low) or _REPLACE_YES.search(low)) or re.search(r"\b(no|not now)\b", low):
                return end("Okay. You can order a replacement any time in the app. Take care.")
            m["rstage"] = "verify"
            if _ADDRESS_CHANGE.search(low):
                return say("A new card can only go to your registered address, for security; changing it needs a branch visit. "
                           "To send it there, please tell me your year of birth and registered pincode.")
            return say("To send a replacement, please confirm your year of birth and the pincode of your registered address.")
        if m["rstage"] == "verify":
            if _ADDRESS_CHANGE.search(low) and not re.search(r"\b\d{6}\b", low):
                return say("A new card can only go to your registered address, for security; changing it needs a branch visit. "
                           "Please tell me your year of birth and registered pincode to send it there.")
            r = self._verify(s, m, low, call)
            if r:
                return say(r)
            t = m["targets"][0]
            card = s.st["customers"][s.customer]["cards"][t]
            fee = s.st["replacement_fee"].get(card.get("reason", "lost"), 200)
            area = s.st["customers"][s.customer]["address"].split(",")[-1].strip()
            m["rstage"] = "confirm"
            feeline = f"the fee is {_rupees(fee)}" if fee else "there's no fee for a stolen card"
            return say(f"A new card goes to your registered address in {area} in 5 to 7 working days; {feeline}. Shall I order it?")
        if m["rstage"] == "confirm":
            if _ADDRESS_CHANGE.search(low):
                return say("I can only send it to your registered address. Shall I order it there?")
            if _YES.search(low) and not _NO.search(low):
                for t in m["targets"]:
                    call("order_replacement", last4=t, confirmed=True)
                return end("Ordered. You'll get an SMS when it's dispatched. Take care.")
            return end("Okay, no replacement for now. You can order one in the app any time.")
        return say("How else can I help?")

    def _describe(self, txns: list[dict], now: datetime) -> str:
        groups: dict = {}
        for x in txns:
            groups.setdefault((x["merchant"], x["when"][:10]), []).append(x)
        parts = []
        for (merchant, _d), xs in groups.items():
            if len(xs) == 1:
                parts.append(f"{merchant}, {_rupees(xs[0]['amount'])}, {self._when(xs[0]['when'], now)}")
            else:
                amts = {x["amount"] for x in xs}
                each = f"{_rupees(xs[0]['amount'])} each" if len(amts) == 1 else " and ".join(_rupees(x["amount"]) for x in xs)
                parts.append(f"{len(xs)} at {merchant}, {each}, {self._when(xs[0]['when'], now).split(' at ')[0]}")
        return "; ".join(parts)

    @staticmethod
    def _pick_txns(low: str, txns: list[dict]) -> list[str]:
        if re.search(r"\b(all|every|each|all three|all of them|both)\b", low):
            cand = [t for t in txns if t["when"][:10] == txns[0]["when"][:10]] if not re.search(r"\b(all of them|every one)\b", low) else txns
            if "both" in low:
                cand = cand[:2]
            if re.search(r"\b(atm|withdrawal)\b", low):
                cand = [t for t in txns if "atm" in t["merchant"].lower()]
            return [t["id"] for t in cand]
        out = []
        for t in txns:
            amt = str(t["amount"])
            if amt in low.replace(",", "") or t["merchant"].lower().split()[0] in low:
                out.append(t["id"])
        return out

    @staticmethod
    def _when(w: str, now: datetime) -> str:
        d = datetime.fromisoformat(w)
        day = "tonight" if d.date() == now.date() and d.hour >= 18 else "today" if d.date() == now.date() else d.strftime("%-d %B")
        h = d.hour % 12 or 12
        return f"{day} at {h}:{d.minute:02d} {'am' if d.hour < 12 else 'pm'}" if d.date() == now.date() else day


def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
