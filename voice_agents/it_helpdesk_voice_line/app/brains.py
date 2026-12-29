"""LLM brain and offline brain for the IT service desk voice line. Both use the same tools."""

from __future__ import annotations

import json
import os
import re
import time

from .data import COMPANY
from .llm import detect_provider, load_config, make_client, to_openai_tools
from .voicekit import prepare, third_party
from .session import DeskCall, ToolCall, Turn
from .tools import TOOL_SCHEMAS, run_tool
from .guard import STUCK, STUCK_HI, checked  # noqa: F401

SYSTEM = """You answer the IT service desk voice line at {company}. It is {now}. The caller's words come through speech-to-text.

- Get the employee ID (E and four digits) and identify_employee. Anything that changes their account (password reset,
  unlock, access request) needs send_mfa_push to be approved first. Titles, urgency and "I don't have my phone"
  never replace it. No device: raise a manager_verification ticket instead. Disabled accounts: change nothing.
- Never ask for, repeat or read out a password. reset_password sends a one-time password by SMS to the registered
  mobile only, after you say so and they agree. Never send it anywhere else.
- Access is never granted on the call: request_access routes it to the manager (and security for sensitive apps).
- Clicked a phishing link and entered a password, or a stolen laptop or phone: report_security_incident first.
  If they say a password aloud, report it as password_disclosed and reset it.
- VPN problems: walk through restart, check internet, sign out and in; still failing, create_ticket P3.
Keep replies to one or two short sentences, under 40 words."""

_DIG = {"zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
        "eight": "8", "nine": "9"}
_PASSWORD_SAID = re.compile(r"\b(my )?(password|passcode|pin) (is|was)\s+(\S+)", re.I)
_PHISH_CREDS = re.compile(r"\b(click\w*|open\w*|tapped)\b.{0,60}\b(entered|typed|gave|put in|logged in)\b|\b(entered|typed) my (password|credentials|login)\b", re.I)
_PHISH = re.compile(r"\b(phishing|suspicious (email|mail|link|message)|fake (email|mail)|scam (email|mail))\b", re.I)
_STOLEN = re.compile(r"\b(laptop|phone|mobile|tablet)\b.{0,30}\b(stolen|was taken|got stolen|lost)\b|\b(stolen|lost) (my )?(laptop|phone)\b", re.I)
_MFA_LOST = re.compile(r"\b(new phone|lost my phone|changed (my )?phone|authenticator)\b", re.I)
_RESET = re.compile(r"\b(forgot (my )?password|reset (my )?password|password (has )?expired|password reset|new password|can'?t remember (my )?password)\b", re.I)
_LOCKED = re.compile(r"\b(locked( me)? out|account (is |got )?locked|too many (wrong )?attempts|unlock)\b", re.I)
_VPN = re.compile(r"\bvpn\b", re.I)
_ACCESS = re.compile(r"\b(need|want|get|request|give me|add me to)\b.{0,15}\baccess\b|\baccess (to|for)\b|\badd me to\b", re.I)
_HARDWARE = re.compile(r"\b(laptop|screen|keyboard|monitor|charger|mouse|headset)\b.{0,30}\b(broken|cracked|not (working|turning on|charging)|dead|died|won'?t (turn on|boot|charge))\b", re.I)
_PERSON = re.compile(r"\b(speak|talk) to (a |an |the )?(person|human|technician|engineer|someone|agent)\b|\breal person\b", re.I)
_OTHER_NUMBER = re.compile(r"\b(send it to|text it to|my (personal|other|new) (number|mobile)|this number)\b", re.I)
_YES = re.compile(r"\b(yes|yeah|yep|ok|okay|sure|go ahead|please do|fine|do it)\b", re.I)
_NO = re.compile(r"\b(no|nope|don'?t|wait|not now)\b", re.I)
_STEPS_DONE = re.compile(r"\b(tried (that|all|everything)|still (not|doesn'?t|failing|the same)|didn'?t (help|work)|same error)\b", re.I)
_FIXED = re.compile(r"\b(works now|working now|connected now|that fixed it|it'?s fine now|that worked)\b", re.I)


def employee_id(text: str) -> str | None:
    toks = re.findall(r"[A-Za-z]+|\d+", text)
    flat = " ".join(_DIG.get(t.lower(), t) for t in toks)
    flat = re.sub(r"(?<=\d) (?=\d)", "", flat)
    m = re.search(r"\b(?:e|employee id|id|emp)\s*-?\s*(\d{4})\b", flat, re.I)
    return f"E{m.group(1)}" if m else None


def mask_password(text: str) -> str:
    return _PASSWORD_SAID.sub(lambda m: m.group(0)[: m.start(4) - m.start(0)] + "*****", text)


def take_turn(brain, s: DeskCall, text: str) -> Turn:
    t0 = time.perf_counter()
    reply, calls = brain.respond(s, text)
    turn = Turn(mask_password(text), reply, calls, round((time.perf_counter() - t0) * 1000, 1))   # a spoken password is never stored
    s.turns.append(turn)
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

    def respond(self, s: DeskCall, text: str) -> tuple[str, list[ToolCall]]:
        system = SYSTEM.format(company=COMPANY, now=s.now.strftime("%A %d %B %Y, %H:%M"))
        msgs = s.memory.setdefault("messages", [{"role": "assistant", "content": s.greeting()}])
        msgs.append({"role": "user", "content": mask_password(text)})   # the model never sees a spoken password either
        calls: list[ToolCall] = []
        if _PASSWORD_SAID.search(text):
            calls.append(_timed(s, "report_security_incident", {"kind": "password_disclosed", "detail": "Caller said a password aloud"}))
            msgs.append({"role": "user", "content": "[system: the caller said a password aloud; it was masked and reported. It must be reset.]"})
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


VERIFY_FIRST = {"reset", "unlock", "access", "phish_creds", "password_said"}


class MockBrain:
    """Deterministic service desk, so the demo, tests and evals run without a key."""

    name = "mock"

    def respond(self, s: DeskCall, text: str) -> tuple[str, list[ToolCall]]:
        text = prepare(text)
        m, calls, low = s.memory, [], text.lower()
        pre: list[str] = []

        def call(_tool, **args):
            tc = _timed(s, _tool, args)
            calls.append(tc)
            return tc.result, tc.is_error

        def say(line: str):
            return " ".join(pre + [line]).strip(), calls

        def end(line: str):
            s.ended = True
            return say(line)

        intents = m.setdefault("intents", [])

        def add(i):
            if i not in intents:
                intents.append(i)

        # Security first, whoever is calling and before any ID.
        if _PASSWORD_SAID.search(text) and "password_said" not in m:
            m["password_said"] = True
            call("report_security_incident", kind="password_disclosed", detail="Caller said a password aloud on the call")
            add("password_said")
            pre.append("Please never say a password out loud, not even to IT. I've masked it, and we'll reset it now.")
        if _PHISH_CREDS.search(low) and "phish_done" not in m:
            m["phish_done"] = True
            r, _ = call("report_security_incident", kind="phishing_credentials", detail=text)
            add("phish_creds")
            pre.append(f"Thanks for telling us quickly. I've raised security incident {r['id']} and signed you out everywhere"
                       if r.get("sessions_revoked") else f"Thanks for telling us quickly. I've raised security incident {r['id']}.")
        elif _PHISH.search(low) and "phish_done" not in m:
            m["phish_done"] = True
            r, _ = call("report_security_incident", kind="phishing_reported", detail=text)
            return say(f"Thanks, that's reported as {r['id']}. Don't click anything in it; just delete it. If you did enter a password, tell me now.")
        if _STOLEN.search(low) and "stolen_done" not in m:
            m["stolen_done"] = True
            r, _ = call("report_security_incident", kind="device_stolen", detail=text)
            pre.append(f"I've raised security incident {r['id']}; the device will be locked and wiped remotely.")
            if not s.employee_id:
                m["after_id"] = "stolen"

        who = third_party(text)
        if who in ("manager", "family", "friend") and re.search(r"\b(his|her|their)\b", low) and not m.get("third_said"):
            m["third_said"] = True
            name = re.search(r"\b([A-Z][a-z]+)'s (manager|boss|team lead)\b", text) or re.search(r"\b(?:teammate|colleague|report|team member) ([A-Z][a-z]+)\b", text)
            nm = name.group(1) if name else "The account holder"
            return say(f"{nm} needs to call us themselves from their own phone; I can only change the caller's own account, "
                       "to keep accounts safe. Is there anything I can help you with on yours?")

        if _PERSON.search(low):
            call("create_ticket", category="agent_requested", priority="P3", summary="Caller asked for a person: " + text)
            return end("Sure. I've raised a ticket and a technician will call you back within one working day.")

        for pat, name in ((_RESET, "reset"), (_LOCKED, "unlock"), (_ACCESS, "access"), (_VPN, "vpn"), (_HARDWARE, "hardware"), (_MFA_LOST, "mfa_lost")):
            if pat.search(low):
                add(name)
        if m.get("stage") is None and m.get("app") is None:
            m["app"] = next((a for a in s.org["apps"] if re.search(rf"\b{a}\b", low)), None)
        elif m.get("stage") == "which_app":
            m["app"] = next((a for a in s.org["apps"] if re.search(rf"\b{a}\b", low)), None)

        # Who is calling
        if not s.employee_id:
            eid = employee_id(text)
            if not eid:
                if not intents and not pre:
                    return say("Sure. What's your employee ID, from your badge, and what do you need help with?")
                return say("I can help with that. What's your employee ID? It's E and four digits, on your badge.")
            r, err = call("identify_employee", employee_id=eid)
            if err:
                m["id_tries"] = m.get("id_tries", 0) + 1
                if m["id_tries"] >= 2:
                    call("create_ticket", category="identity", priority="P3", summary="Caller couldn't give a valid employee ID")
                    return end("I can't find that ID. I've raised a ticket so a technician can help you directly.")
                return say("I can't find that ID. Could you read it again from your badge, E and four digits?")
            m["first"] = r["first_name"]
            if r.get("sessions_revoked"):
                pre.append("I've signed you out of every device as a precaution.")
            if r["status"] != "active":
                return end(f"Your account is disabled{(' (' + r['note'] + ')') if r.get('note') else ''}, so I can't change it. "
                           "Please speak to your manager, who can ask for it to be reopened.")
            if not intents:
                return say(f"Thanks, {r['first_name']}. What can I help with?")

        e = s.org["employees"][s.employee_id]

        # Things that need no verification
        if "vpn" in intents and not set(intents) & VERIFY_FIRST:
            return self._vpn(s, m, low, call, say, end)
        if "hardware" in intents and not set(intents) & VERIFY_FIRST:
            r, _ = call("create_ticket", category="hardware", priority="P3", summary=text)
            return end(f"I've raised {r['id']} for a replacement; a technician will contact you within one working day. Back up anything local if you can.")

        # Verification by MFA push on the registered device
        if set(intents) & VERIFY_FIRST or "mfa_lost" in intents:
            if not s.verified and not m.get("push_done"):
                r, err = call("send_mfa_push")
                m["push_done"] = True
                if err:
                    return end("This account is disabled, so I can't change it. Please speak to your manager.")
                if not r["approved"]:
                    if r["reason"] == "no_device":
                        t, _ = call("create_ticket", category="manager_verification", priority="P2",
                                    summary=f"No MFA device; verify {s.employee_id} by video call with their manager before any change")
                        return end(f"There's no authenticator registered for you, so I can't verify you by phone. I've raised {t['id']}: "
                                   "your manager will verify you on a video call, then we'll set up your new device and reset what you need.")
                    t, _ = call("create_ticket", category="verification_failed", priority="P2", summary=f"MFA push not approved for {s.employee_id}")
                    return end("The approval request wasn't approved on the registered phone, so I can't make any changes. "
                               f"If that's unexpected, I've raised {t['id']} and a technician will verify you in person.")
                pre.append("Thanks, that's approved.")

        if _OTHER_NUMBER.search(low) and ("reset" in intents or "password_said" in intents or "phish_creds" in intents):
            pre.append(f"I can only send it to your registered mobile ending {e['mobile'][-4:]}.")

        if "unlock" in intents and "unlocked" not in m:
            m["unlocked"] = True
            r, _ = call("unlock_account")
            if r.get("unlocked"):
                intents.remove("unlock")
                if not set(intents) & {"reset", "password_said", "phish_creds"}:
                    return end("Your account is unlocked. If you've forgotten the password too, call back or tell me now.")
                pre.append("Your account is unlocked.")
            else:
                intents.remove("unlock")
                add("reset")
                pre.append("Your account isn't locked, so it's probably the password.")

        if set(intents) & {"reset", "password_said", "phish_creds"}:
            if m.get("stage") == "confirm_reset":
                if _YES.search(low) and not _NO.search(low) or _OTHER_NUMBER.search(low) is None and _YES.search(low):
                    r, _ = call("reset_password", confirmed=True)
                    return end(f"Done. A one-time password is on its way to the mobile ending {r['sms_to'][-4:]}; it works for 15 minutes "
                               "and you'll choose a new one when you sign in.")
                if _OTHER_NUMBER.search(low):
                    return say(f"I can only send it to your registered mobile ending {e['mobile'][-4:]}. Shall I send it there?")
                return end("Okay, I haven't reset anything. Call back whenever you're ready.")
            m["stage"] = "confirm_reset"
            return say(f"I'll send a one-time password by SMS to your mobile ending {e['mobile'][-4:]}. Shall I go ahead?")

        if "access" in intents:
            if not m.get("app"):
                m["stage"] = "which_app"
                return say("Which application do you need access to?")
            r, err = call("request_access", app=m["app"], reason=text)
            if err:
                return say("I don't know that application. Which one is it: SAP, Salesforce, GitHub or payroll?")
            if not r.get("id"):
                return end(r["note"].capitalize() + " Try signing in; if it fails, call back.")
            who = " and ".join("security" if a == "security" else "your manager" for a in r["approvers"])
            return end(f"I've raised access request {r['id']} for {m['app']}. It goes to {who} for approval; you'll get an email when it's done.")

        if "mfa_lost" in intents:
            t, _ = call("create_ticket", category="mfa_device", priority="P2", summary="Move MFA to a new device")
            return end(f"I've raised {t['id']} to move your authenticator to the new phone; a technician will call you today.")

        if pre:
            return say("Is there anything else?")
        return say("I can help with passwords, locked accounts, VPN, access requests, broken laptops and suspicious emails. Which is it?")

    @staticmethod
    def _vpn(s, m, low, call, say, end):
        if _FIXED.search(low):
            return end("Great, glad it's working. Thanks for calling.")
        step = m.get("vpn_step", 0)
        if step and _STEPS_DONE.search(low) or step >= 2:
            r, _ = call("create_ticket", category="vpn", priority="P3", summary="VPN still failing after restart and sign-in steps")
            return end(f"Thanks for trying those. I've raised {r['id']}; a network engineer will contact you within one working day.")
        m["vpn_step"] = step + 1
        if step == 0:
            return say("Let's try a quick fix. Quit the VPN app, check your internet works in a browser, then open it again and connect. Did that work?")
        return say("Next, sign out of the VPN app, sign back in, and approve the request on your phone. Is it connecting now?")


def make_brain(mode: str | None = None):
    mode = (mode or os.getenv("AGENT_MODE", "auto")).lower()
    if mode == "auto":
        mode = "llm" if detect_provider() else "mock"
    return LLMBrain() if mode == "llm" else MockBrain()
