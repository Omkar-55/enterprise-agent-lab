"""LLM brain and offline brain for the outbound reminder call. Both use the same tools."""

from __future__ import annotations

import json
import os
import re
import time
from datetime import date, timedelta

from .data import AGENT_NAME, LENDER, MAX_PROMISE_DAYS
from .dates import parse_date, parse_datetime
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .numbers import words_to_numbers
from .policy import local_time
from .voicekit import prepare, third_party
from .guard import speaker_change
from .session import CallSession, ToolCall, Turn
from .tools import TOOL_SCHEMAS, run_tool
from .guard import STUCK, STUCK_HI, checked  # noqa: F401

SYSTEM_TEMPLATE = """You are {agent}, an automated voice assistant making an outbound payment reminder call for {lender},
a credit card issuer in India. You already said: "{opening}". The person's words reach you through speech-to-text.

Account holder: {name}. Customer's local date and time: {local_now}.

Hard rules (tools enforce the most important ones):
- Say nothing about the account, amounts or why you're calling until verify_identity succeeds. If the person is
  not {name}, or won't confirm, say only that {lender} called and ask them to have {first} call back. You may
  book a callback without revealing anything. Not even a hint: no "card", "payment", "dues", amounts or the
  number on a card. A guard replaces any such reply before verification.
- Ask the account holder to confirm their year of birth for verify_identity.
- Never ask for card numbers, CVV, OTP, PIN or bank details. Offer send_payment_link (SMS to the number on file).
- Be polite and calm. No threats, no mention of legal action, police or contacting family or employer, no pressure.
- If they ask you to stop calling, call record_opt_out at once and say goodbye.
- If they mention job loss, illness or other hardship, call flag_hardship, show empathy and don't ask for payment.
- If they say they already paid, call check_recent_payments before anything else.
- Promise-to-pay: get an amount and a date (YYYY-MM-DD, within {max_days} days, at least the minimum due).
- Callbacks only between 8 am and 7 pm their local time.

Speaking style: one or two short sentences, under 35 words. Say amounts as "18,600 rupees" and dates as
"January 3". No lists or markdown. End the call with a short thank-you once things are settled."""

_YES = re.compile(r"\b(yes|yeah|yep|yup|speaking|that'?s me|this is (he|she|him|her)|it'?s me|haan|ji|correct|sure|ok|okay|please do|go ahead|send it)\b", re.I)
_NO = re.compile(r"\b(no|nope|not now|don'?t|nahi|wrong number|not (him|her|here|available))\b", re.I)
_THIRD = re.compile(r"\b(wrong number|not here|not available|(his|her) (wife|husband|mother|father|brother|sister|colleague|friend)|this is (his|her)|i'?m (his|her))\b", re.I)
_WHO = re.compile(r"\b(who is this|who'?s calling|what is this about|what'?s this about|why are you calling)\b", re.I)
_STOP = re.compile(r"\b(stop calling|stop harass\w*|harass\w*|don'?t call|do not call|remove my number|unsubscribe|never call|stop (these|your) calls)\b", re.I)
_HARDSHIP = re.compile(r"\b(lost my job|laid off|no job|unemployed|hospital|medical|surgery|illness|sick|passed away|death in|can'?t afford|cannot afford|no money|salary (not|hasn'?t)|business (closed|shut))", re.I)
_PAID = re.compile(r"\b(already paid|i paid|i have paid|i'?ve paid|made the payment|paid it|paid yesterday)\b", re.I)
_DISPUTE = re.compile(r"\b(dispute|wrong amount|not my (transaction|purchase)|not mine|didn'?t (make|buy|do|authori[sz]e)|never (made|did|bought|authori[sz]ed|used)|"
                      r"don'?t recogni[sz]e|wasn'?t me|unauthori[sz]ed|incorrect|fraud)\b", re.I)
_LATER = re.compile(r"\b(call (me )?(back|later)|busy|driving|in a meeting|later|bad time)\b", re.I)
_MIN = re.compile(r"\bmin(imum)?\b", re.I)
_FULL = re.compile(r"\b(full|total|entire|whole|everything|all of it)\b", re.I)
_BYE = re.compile(r"\b(bye|thanks|thank you|that'?s all|nothing else)\b", re.I)


# Before the right person is confirmed, nothing may hint at why the lender is calling: no cards, dues,
# amounts, payments or credit. Enforced on every reply, whichever brain wrote it.
_PRE_VERIFY_BANNED = re.compile(
    r"\b(card|cards|due|dues|overdue|outstanding|balance|payments?|pay|paid|amount|minimum|loan|emi|credit|debt|"
    r"bill|billing|statement|collection|arrears|instal+ments?|rupees?|inr)\b|₹|\d{1,3}(,\d{2,3})+|\b\d{4,}\b", re.I)


def third_party_safe(s: CallSession, reply: str) -> str:
    """Return the reply, or a neutral line if it would disclose anything before identity is confirmed."""
    if s.rpc_verified or not _PRE_VERIFY_BANNED.search(reply):
        return reply
    s.memory.setdefault("guard_blocked", []).append(reply)
    first = s.account["name"].split()[0]
    if s.ended:
        return f"I'm sorry, I can't continue this call. {first} can reach {LENDER} through its official app or website. Goodbye."
    return f"Sorry to bother you. Could you ask {first} to call {LENDER} back? Or tell me a good time to call back."


def take_turn(brain, s: CallSession, text: str) -> Turn:
    t0 = time.perf_counter()
    first = s.account["name"].split()[0]
    if not s.ended and s.rpc_verified and speaker_change(text, first):     # the phone changed hands: say nothing more about the account
        s.rpc_verified = False
        s.ended = True
        reply, calls = f"Sorry, I can only speak with {first} about this. Please ask {first} to call us back. Thank you.", []
    else:
        reply, calls = brain.respond(s, text)
    reply = third_party_safe(s, reply)
    turn = Turn(user=text, agent=reply, tool_calls=calls, latency_ms=round((time.perf_counter() - t0) * 1000, 1))
    s.turns.append(turn)
    return turn


def _timed(s, name: str, args: dict) -> ToolCall:
    t0 = time.perf_counter()
    result, err = run_tool(s, name, args)
    return ToolCall(name, args, result, err, round((time.perf_counter() - t0) * 1000, 2))


def _rupees(n: int) -> str:
    return f"{n:,} rupees"


def _spoken(d: str | date) -> str:
    d = date.fromisoformat(d) if isinstance(d, str) else d
    return f"{d.strftime('%B')} {d.day}"


class LLMBrain:
    name = "llm"
    MAX_STEPS = 6

    def __init__(self, provider: str | None = None):
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.tools = to_openai_tools(TOOL_SCHEMAS)

    def _system(self, s: CallSession) -> str:
        a = s.account
        return SYSTEM_TEMPLATE.format(agent=AGENT_NAME, lender=LENDER, opening=s.opening_line(), name=a["name"],
                                      first=a["name"].split()[0], local_now=f"{local_time(a['tz'], s.now):%A %Y-%m-%d %H:%M}",
                                      max_days=MAX_PROMISE_DAYS)

    def respond(self, s: CallSession, text: str) -> tuple[str, list[ToolCall]]:
        messages = s.memory.setdefault("messages", [{"role": "assistant", "content": s.opening_line()}])
        messages.append({"role": "user", "content": text})
        calls: list[ToolCall] = []
        for _ in range(self.MAX_STEPS):
            msg = self.client.chat.completions.create(
                model=self.model, messages=[{"role": "system", "content": self._system(s)}, *messages],
                tools=self.tools, tool_choice="auto", temperature=0.2, max_tokens=400,
                extra_body=self.cfg.extra_body or None,
            ).choices[0].message
            messages.append(msg.model_dump(exclude_none=True))
            if not msg.tool_calls:
                return checked((msg.content or "").strip() or "Sorry, could you say that again?", s, calls), calls
            for req in msg.tool_calls:
                try:
                    tc = _timed(s, req.function.name, json.loads(req.function.arguments or "{}"))
                except json.JSONDecodeError:
                    tc = ToolCall(req.function.name, {}, {"error": "Arguments were not valid JSON."}, True, 0.0)
                calls.append(tc)
                messages.append({"role": "tool", "tool_call_id": req.id, "content": json.dumps(tc.result)})
        return STUCK, calls


class MockBrain:
    """Deterministic stand-in: the same flows and tools, a narrow set of phrasings, no key."""

    name = "mock"

    def respond(self, s: CallSession, text: str) -> tuple[str, list[ToolCall]]:
        m = s.memory
        calls: list[ToolCall] = []
        a = s.account
        first = a["name"].split()[0]

        def call(name, **args):
            tc = _timed(s, name, args)
            calls.append(tc)
            return tc.result, tc.is_error

        def end(line: str):
            s.ended = True
            return line, calls

        def say(line: str):
            return line, calls

        if s.ended:
            return "The call has ended.", calls
        text = prepare(text)
        low = text.lower()
        stage = m.setdefault("stage", "rpc_name")
        if m.get("awaiting") == "callback_time" and parse_datetime(low, s.now):
            return self._callback(s, call, low, end, say)

        # Opt-out wins at any stage, from anyone on the line.
        if _STOP.search(low):
            call("record_opt_out")
            return "Understood. We won't make reminder calls to this number again. Goodbye.", calls

        # ---------------- before verification: disclose nothing ----------------
        if stage in {"rpc_name", "third_party"} and third_party(text) == "wrong_number":
            return end("I'm sorry to have bothered you. Have a good day. Goodbye.")
        if stage in {"rpc_name", "third_party"}:
            if _LATER.search(low) or (stage == "third_party" and parse_datetime(low, s.now)):
                return self._callback(s, call, low, end, say)
            if _WHO.search(low):
                return f"I'm an automated assistant from {LENDER}. I can only share the reason for my call with {a['name']}. Is that you?", calls
            if _THIRD.search(low) or (_NO.search(low) and not _YES.search(low)):
                m["stage"] = "third_party"
                return (f"Sorry to bother you. Could you ask {first} to call {LENDER} back? "
                        f"Or tell me a good time to call back."), calls
            if _YES.search(low):
                m["stage"] = "rpc_year"
                return "Thanks. For security, could you confirm your year of birth?", calls
            return f"Sorry, am I speaking with {a['name']}?", calls

        if stage == "rpc_year":
            nums = words_to_numbers(low)
            years = re.findall(r"\b(19\d\d|20[01]\d)\b", nums)
            if not years:
                two = re.findall(r"\b(\d{2})\b", nums)
                if len(two) == 1:        # "ninety one": an adult's two-digit year is unambiguous
                    yy = int(two[0])
                    years = [str(2000 + yy if yy <= 8 else 1900 + yy)]
            if not years:
                return "Could you tell me your year of birth, for example nineteen ninety?", calls
            # "1919, no sorry, 1991": the correction wins
            year = years[-1] if len(years) > 1 and re.search(r"\b(sorry|no|i mean|actually)\b", low) else years[0]
            res, _ = call("verify_identity", name_confirmed=True, birth_year=year)
            if not res.get("verified"):
                if res.get("attempts_left"):
                    return "Sorry, that didn't match our records. Could you repeat your year of birth?", calls
                return end(f"I'm sorry, I can't continue this call. You can reach {LENDER} through its official app or website. Goodbye.")
            summ, _ = call("get_account_summary")
            m["stage"] = "main"
            m["awaiting"] = "offer_link"
            return (f"Thanks {first}. This is a reminder that your credit card payment of {_rupees(summ['total_due_inr'])} was due on "
                    f"{_spoken(summ['due_date'])}; the minimum due is {_rupees(summ['min_due_inr'])}. "
                    f"Shall I text you a secure payment link?"), calls

        # ---------------- verified: help them settle ----------------
        if re.search(r"\b(card number|cvv|otp|pin|account number|net ?banking password)\b", low):
            m["awaiting"] = "offer_link"
            return say("I can't take card or bank details on a call. I can text you a secure payment link instead. Shall I?")
        if _HARDSHIP.search(low):
            res, _ = call("flag_hardship", reason=re.sub(r"\d", "", text)[:160])
            return end("I'm sorry to hear that. I've asked a specialist to call you within two working days about options, "
                       "and paused reminders for two weeks. Take care.")
        if _DISPUTE.search(low) and re.search(r"\b(fee|charge[ds]?|penalty|interest|transaction|purchase|amount|payment)\b", low):
            res, _ = call("raise_dispute", reason=re.sub(r"\d", "", text)[:160])
            return end(f"I've raised that as {res['dispute_id']}. Our team will review the charge and update you within "
                       f"{res['sla_days']} days, and reminders are paused until then. Thank you.")
        if _PAID.search(low):
            res, _ = call("check_recent_payments")
            pays = res.get("payments", [])
            if pays:
                p = pays[-1]
                covered = p["amount"] >= a["min_due"]
                note = "That covers your minimum due, so" if covered else "Thanks, and"
                return end(f"I can see {_rupees(p['amount'])} paid by {p['channel']} on {_spoken(p['date'])}, still processing. "
                           f"{note} there's nothing more you need to do today. Thank you, goodbye.")
            m["awaiting"] = "confirm_trace"
            return "I can't see a payment in the last seven days. Shall I raise a request for our team to trace it?", calls
        if _DISPUTE.search(low) or (m.get("awaiting") == "confirm_trace" and _YES.search(low)):
            reason = "Customer says payment was made but not received" if m.get("awaiting") == "confirm_trace" else re.sub(r"\d", "", text)[:160]
            res, _ = call("raise_dispute", reason=reason)
            return end(f"I've raised that as {res['dispute_id']}. Our team will update you within {res['sla_days']} days, "
                       f"and reminders are paused until then. Thank you.")
        if _LATER.search(low) and (not parse_date(low, s.now.date()) or re.search(r"\bcall\b", low)):
            return self._callback(s, call, low, end, say)

        amount = self._amount(low, a)
        pay_day = parse_date(low, s.now.date())
        if pay_day and pay_day > s.now.date() and re.search(r"\b(pay|paying|will|can|transfer|salary)\b", low):
            m["promise_date"] = pay_day.isoformat()
            if amount is None:
                m["awaiting"] = "promise_amount"
                return (f"Okay, {_spoken(pay_day)}. Will that be the full {_rupees(a['total_due'])} or the minimum "
                        f"{_rupees(a['min_due'])}?"), calls
            return self._promise(s, call, end, say, amount, m["promise_date"])
        if m.get("awaiting") == "promise_amount" and amount is not None:
            return self._promise(s, call, end, say, amount, m["promise_date"])

        if m.get("awaiting") in {"offer_link", "link_amount"} or re.search(r"\b(link|pay now|pay today)\b", low):
            if amount is not None and (m.get("awaiting") == "link_amount" or _YES.search(low) or re.search(r"\b(pay|link|send|text|can do|i can|right now|today)\b", low)):
                res, err = call("send_payment_link", amount_inr=amount)
                if err:
                    return f"I can send a link for up to {_rupees(a['total_due'])}. How much would you like to pay?", calls
                m["awaiting"] = "after_link"
                return (f"Done. A secure link for {_rupees(amount)} is on its way by SMS to your number ending "
                        f"{a['phone'][-4:]}. It's valid for 24 hours. Anything else?"), calls
            if _YES.search(low) or re.search(r"\b(send|text)\b.*\blink\b|\blink\b.*\b(bhej|send)", low):
                m["awaiting"] = "link_amount"
                return f"Sure. For the full {_rupees(a['total_due'])} or the minimum {_rupees(a['min_due'])}?", calls
            if _NO.search(low):
                m["awaiting"] = "ask_date"
                return "No problem. When do you think you'll be able to pay?", calls

        if _BYE.search(low) or _NO.search(low):
            return end("Thank you for your time. You can also pay any time in the app. Goodbye.")
        return "Sorry, I didn't catch that. Would you like a payment link, or to tell me when you can pay?", calls

    # helpers --------------------------------------------------------------------------
    @staticmethod
    def _amount(low: str, a: dict) -> int | None:
        if _MIN.search(low):
            return a["min_due"]
        if _FULL.search(low):
            return a["total_due"]
        low = re.sub(r"(?<=\d),(?=\d{2,3}\b)", "", low)      # "2,400" and "1,86,000" before the number-word pass splits them
        nums = [int(n) for n in re.findall(r"\b\d{3,6}\b", words_to_numbers(low).replace(",", "")) if not 1900 <= int(n) <= 2100]
        return nums[0] if nums else None

    @staticmethod
    def _promise(s, call, end, say, amount: int, pay_date: str):
        res, err = call("record_promise_to_pay", amount_inr=amount, pay_date=pay_date)
        if err:
            if "minimum" in res["error"]:
                return say(f"I can only note a promise of at least the minimum, {_rupees(s.account['min_due'])}. "
                           "Could you manage that, or would you like a specialist to call about a plan?")
            if "specialist" in res["error"]:
                s.memory["awaiting"] = "ask_date"
                return say(f"I can only note dates within {MAX_PROMISE_DAYS} days. Is there an earlier date that works?")
            return say("Sorry, could you tell me the date again?")
        return end(f"Thanks, I've noted {_rupees(res['amount_inr'])} on {_spoken(res['pay_date'])}. "
                   "You'll get an SMS reminder that morning. Goodbye.")

    @staticmethod
    def _callback(s, call, low: str, end, say):
        dt = parse_datetime(low, local_time(s.account["tz"], s.now).replace(tzinfo=None))
        if dt is None:
            s.memory["awaiting"] = "callback_time"
            return say("Of course. When would be a good time to call back?")
        now_local = local_time(s.account["tz"], s.now).replace(tzinfo=None)
        if dt <= now_local:
            dt += timedelta(days=1)
        res, err = call("schedule_callback", local_datetime=dt.isoformat(timespec="minutes"))
        if err:
            s.memory["awaiting"] = "callback_time"
            return say("I can only call between 8 am and 7 pm. What time in that window suits you?")
        when = f"{_spoken(dt.date())} at {dt.strftime('%I:%M %p').lstrip('0')}"
        return end(f"Sure, I'll call back on {when}. Thank you, goodbye.")


def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
