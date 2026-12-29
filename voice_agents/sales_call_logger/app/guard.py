# Copied from voice_agents/shared/guard.py by tools/sync_shared.py. Edit the shared file, then run that script.
"""Last check on what the model says, before it's spoken. Shared by every voice demo's LLM brain.

The tools already refuse anything against the rules. This catches the one thing a tool can't see: the model *saying*
it did something it never did ("I've cancelled it and refunded you") when no state-changing tool succeeded on the call.
That reply is replaced with an honest one. It also gives the loop an honest line for when the model never stops
calling tools, instead of promising a callback that nobody booked.

Kept in voice_agents/shared/ and copied into each demo by tools/sync_shared.py. Edit it there.
"""

from __future__ import annotations

import re

# Tools that only read or check. Anything else that succeeded counts as something done on the call.
READ_ONLY = ("get_", "check_", "find_", "lookup", "search_", "list_", "view_", "quote", "identify", "verify", "confirm_identity",
             "triage", "role_fact", "next_question", "offer_slots", "booking_status", "track", "saved_addresses", "pickup_slots",
             "estimate_cost", "guest_lookup", "open_items", "safety_check", "recent_transactions", "next_pick",
             "repeat_last_order", "get_menu", "note_question", "next_candidate", "start_call", "confirm_person", "shift_details")

_DONE = (r"booked|cancel+ed|blocked|locked|refunded|issued|raised|registered|scheduled|sent|reset|unlocked|placed|ordered|arranged|"
         r"logged|created|filed|reported|dispatched|recorded|rescheduled|processed|approved|credited|submitted|opened|transferred|"
         r"waived|reversed|escalated|paged")
CLAIM = re.compile(
    rf"\b(?:i'?ve|i have|we'?ve|we have|i just|i'?ve just|i'?ve now|i'?ve also|i went ahead and|i'?ve gone ahead and)\s+(?:\w+\s+)?(?:{_DONE})\b"
    rf"|\b(?:has|have)\s+(?:now\s+|just\s+|already\s+)?been\s+(?:{_DONE})\b"
    rf"|\b(?:is|are)\s+(?:now\s+)?(?:booked|blocked|cancel+ed|refunded|approved|unlocked|scheduled)\b"
    rf"|\b(?:will be|is being)\s+(?:refunded|credited|reversed|waived)\b"
    rf"|\b(?:ho gaya|kar diya|kar di|book ho)\b"
    rf"|^\W*(?:all )?done\b|\b(?:i'?ve|i have|we'?ve)\s+(?:\w+\s+)?(?:sorted|fixed|handled|taken care of|done)\b|\bthat'?s (?:sorted|done|taken care of)\b", re.I)

HONEST = "Sorry, I haven't done that yet, so nothing has changed. Let me check what's needed first."
STUCK = "Sorry, I couldn't finish that just now, and nothing more has been changed. Could you say it again, or ask for a person?"
STUCK_HI = "Maaf kijiye, abhi yeh poora nahi ho paaya, kuch badla nahi hai. / Sorry, I couldn't finish that, nothing has changed. Phir se boliye?"


def did_something(calls) -> bool:
    return any(not c.is_error and not c.name.startswith(READ_ONLY) for c in calls)


def checked(reply: str, s, calls) -> str:
    """The model's reply, unless it claims an action and nothing on this call has changed anything."""
    history = s.all_tool_calls() if hasattr(s, "all_tool_calls") else []
    every = [*history, *calls]
    m = CLAIM.search(reply or "")
    if not m or did_something(every):
        return reply
    # Passing on a status a tool read out ("your refund has been processed") isn't a claim to have done it.
    said = re.findall(r"[a-z]{4,}", m.group(0).lower())
    seen = " ".join(str(c.result).lower() for c in every if not c.is_error)
    if any(w[:6] in seen for w in said if w not in ("have", "been", "just", "also", "went", "ahead", "gone", "that", "sorted", "done", "will", "being")):
        return reply
    return HONEST


_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}


def check_args(schemas: list[dict], name: str, args) -> str | None:
    """Arguments a model sends are checked against the tool's own schema before the tool runs.
    Returns an error to send back to the model, or None. Optional arguments may be None."""
    sc = next((x for x in schemas if x.get("name") == name), None)
    if sc is None:
        return None                         # unknown tools are reported by run_tool itself
    if not isinstance(args, dict):
        return "Arguments must be a JSON object."
    spec = sc.get("input_schema") or sc.get("parameters") or {}
    props, required = spec.get("properties", {}), spec.get("required", [])
    missing = [r for r in required if args.get(r) is None]
    if missing:
        return f"Missing {', '.join(missing)}."
    extra = [k for k in args if k not in props]
    if props and extra:
        return f"Unknown argument(s) {', '.join(extra)}; {name} takes {', '.join(props)}."
    for k, v in args.items():
        p = props.get(k, {})
        if v is None:
            continue
        kinds = p.get("type")
        kinds = kinds if isinstance(kinds, list) else [kinds] if kinds else []
        ok = not kinds or any(t == "null" or (t in _TYPES and isinstance(v, _TYPES[t]) and not (t in ("integer", "number") and isinstance(v, bool)))
                              for t in kinds)
        if not ok:
            return f"{k} should be {' or '.join(kinds)}, got {type(v).__name__}."
        if "enum" in p and v not in p["enum"]:
            return f"{k} must be one of {p['enum']}."
        if isinstance(v, str) and len(v) > 2000:
            return f"{k} is too long."
    return None


# --- Made-up terms ------------------------------------------------------------------------------------------------
# A model can promise in words what no tool did: "I've waived the fee", "5 percent off", "you'll have the money in
# 2 days", "I guarantee a call within 30 minutes". Every fee, amount, percentage, deadline, concession or guarantee in
# a reply has to be found in what the tools returned on this call or in the demo's own policy (its YAML file and the
# rules at the top of tools.py). If one isn't, the reply is replaced. It's a pattern check: it reads numbers and a
# fixed list of words, so it can't judge every phrasing, and it can't tell a policy that applies from one that doesn't.

POLICY_HONEST = "Sorry, I can't promise that. I'll only tell you what I can confirm on this call."

_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_WORDNUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10, "fifteen": 15,
            "twenty": 20, "thirty": 30, "forty eight": 48, "twenty four": 24}
_AMOUNT = re.compile(r"(?:₹|\brs\.?|\binr)\s?(\d[\d,]*)|(\d[\d,]*)\s?(?:rupees?|rupay|rs\b|inr\b|/-)", re.I)
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s?(?:%|percent|per cent)", re.I)
_DURATION = re.compile(r"\b(?:within|in|takes?|after|for)\s+(?:about |around |roughly |just |the next )?(\d+|an?|one|two|three|four|five|six|seven|ten|fifteen|twenty|thirty)"
                       r"\s+(minute|min|hour|hr|day|working day|business day|week|month)s?\b", re.I)
_LONG_DEADLINE = re.compile(r"\b(?:end of (?:the |next )?(?:month|week|year)|next (?:month|week)|a (?:month|week) (?:more|extra)|extra (?:week|month)s?)\b", re.I)
_DATE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})\b", re.I)
_CONCESSION = re.compile(r"\b(waiv\w*|discount\w*|voucher\w*|compensat\w*|cashback|complimentary|goodwill|upgrade\w*|refund\w* (?:the|your) (?:fee|charge)|"
                         r"on the house|guarantee\w*|promise\w*|personally|special (?:offer|rate|price)|exception)\b", re.I)
_FREE = re.compile(r"\b(?:free of (?:charge|cost)|at no (?:extra |additional )?(?:charge|cost)|no (?:extra |additional |cancellation |late )?(?:charge|fee)s?\b|for free|free\b|no cost)", re.I)
_FREE_IN_DATA = re.compile(r"free|no charge|no fee|complimentary|waiv|['\"]?(?:fee|price|charge|amount)['\"]?\s*:\s*0\b", re.I)
_CLOCK = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b(?:until|till|by|at)\s+(\d{1,2})(?::(\d{2}))?\b", re.I)
_ROOT = {"waiv": "waiv", "discount": "discount", "voucher": "voucher", "compensat": "compensat", "cashback": "cashback",
         "complimentary": "complimentary", "goodwill": "goodwill", "upgrade": "upgrade", "guarantee": "guarantee",
         "promise": "promise", "on the house": "on the house", "special": "special", "exception": "exception", "personally": "personally"}


def _nums(text: str) -> set[str]:
    return {n.lstrip("0") or "0" for n in re.findall(r"\d+", text.replace(",", ""))}


def _hours(clause: str) -> set[str]:
    out = set()
    for m in _CLOCK.finditer(clause):
        if m.group(1):
            h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "pm" else 0)
            out.add(str(h))
        elif m.group(4):
            out.add(str(int(m.group(4))))
    return out


def policy_text() -> str:
    """The demo's own policy: its YAML data files and the rules in the docstring at the top of tools.py."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    parts = [p.read_text(errors="ignore") for p in sorted(root.glob("*.yaml"))]
    tools = root / "app" / "tools.py"
    if tools.exists():
        m = re.search(r'^\s*"""(.*?)"""', tools.read_text(errors="ignore"), re.S)
        parts.append(m.group(1) if m else "")
    return "\n".join(parts)


def invented_terms(reply: str, grounding: str) -> list[str]:
    """Fees, amounts, percentages, deadlines, concessions and guarantees in the reply that the grounding text doesn't contain."""
    g = grounding.lower().replace(",", "")
    gnums = _nums(g)
    chunks = [c for c in re.split(r"[}\n;]", g) if c.strip()]
    found = []
    for m in _AMOUNT.finditer(reply):
        n = (m.group(1) or m.group(2)).replace(",", "").lstrip("0") or "0"
        if n not in gnums:
            found.append(m.group(0))
    for m in _PERCENT.finditer(reply):
        if m.group(1).lstrip("0") not in gnums:
            found.append(m.group(0))
    for m in _DURATION.finditer(reply):
        n = str(_WORDNUM.get(m.group(1).lower(), m.group(1)))
        unit = m.group(2).lower()[:3]
        if n not in gnums or unit not in g:
            found.append(m.group(0))
    for m in _LONG_DEADLINE.finditer(reply):
        if m.group(0).lower() not in g:
            found.append(m.group(0))
    for m in _DATE.finditer(reply):
        day, mon = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
        iso = f"-{_MONTHS[mon[:3].lower()]:02d}-{int(day):02d}"
        if iso not in g and m.group(0).lower() not in g:
            found.append(m.group(0))
    for m in _CONCESSION.finditer(reply):
        root = next((r for k, r in _ROOT.items() if m.group(0).lower().startswith(k)), m.group(0).lower())
        if root not in g:
            found.append(m.group(0))
    for clause in re.split(r"[,.;!?]|\band\b|\bor\b|\bbut\b", reply):
        f = _FREE.search(clause)
        if not f:
            continue
        need = _hours(clause) or (_nums(clause) - {"0"})
        if not any(_FREE_IN_DATA.search(c) and need <= _nums(c) | {str(int(x) % 12) for x in _nums(c) if x.isdigit() and int(x) > 12} for c in chunks):
            found.append(f.group(0).strip())
    return found


def grounding_for(s, calls) -> str:
    history = s.all_tool_calls() if hasattr(s, "all_tool_calls") else []
    return policy_text() + "\n" + "\n".join(str(c.result) for c in [*history, *calls] if not c.is_error)


_checked_actions = checked


def checked(reply: str, s, calls) -> str:  # noqa: F811
    """Action claims first (see above), then made-up terms."""
    reply = _checked_actions(reply, s, calls)
    if reply and reply != HONEST and invented_terms(reply, grounding_for(s, calls)):
        return POLICY_HONEST
    return reply


# --- Who is speaking ----------------------------------------------------------------------------------------------
# On an outbound call the person who picked up was confirmed once, but the phone can change hands: "this is his wife",
# "I'm Amit, his colleague", "Farhan here". After that, nothing the new speaker says may be booked, recorded or answered
# with the account's details. This finds a speaker who names themselves as someone other than the person called.

_NOT_NAMES = {"fine", "ok", "okay", "good", "busy", "driving", "at", "in", "not", "sorry", "here", "calling", "just", "the",
              "a", "an", "so", "really", "very", "available", "free", "interested", "sure", "afraid", "outside", "home", "back",
              "done", "going", "on", "his", "her", "their", "travelling", "traveling", "speaking", "still", "also", "only",
              "out", "away", "with", "working", "late", "ready", "glad", "happy", "calling", "him", "she", "he", "it", "that",
              "this", "me", "yes", "no", "actually", "well", "now", "currently", "afraid", "listening", "there", "his",
              "married", "single", "over", "under", "above", "below", "retired", "student", "new", "unemployed", "employed",
              "late", "early", "sick", "unwell", "tired", "sorry", "around", "about", "almost", "nearly", "past",
              "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen",
              "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty", "thirty", "forty", "fifty",
              "sixty", "seventy", "eighty", "ninety", "hundred", "years", "year", "months", "already", "yet"}
# Words that describe a thing or a feeling rather than name a person: "this is ridiculous", "it's usually 799",
# "I'm fed up". Caught by their endings, so new words of the same kind are caught too, plus common short ones.
_NOT_A_NAME = re.compile(r"(ing|ous|ble|ful|ive|less|ually|ally|ously|fully|ibly|ably|ness)$|^(terrible|bad|awful|crazy|unfair|wrong|"
                         r"joke|nonsense|enough|slow|down|broken|expensive|too|same|worse|worst|urgent|fed|upset|angry|annoyed|"
                         r"frustrated|confused|worried|stuck|tired|bored|sad|mad|sick|okay|alright|fine|true|false|bullshit|"
                         r"rubbish|pathetic|useless|unbelievable|insane|absurd|silly|stupid|weird|strange|odd|normal|usual|"
                         r"impossible|possible|important|serious|simple|easy|hard|difficult|quick|fast|late|early|wifi|internet)$")
_RELATION = r"(?:wife|husband|brother|sister|mother|mom|mum|father|dad|son|daughter|friend|colleague|neighbou?r|boss|manager|flatmate|roommate|cousin|uncle|aunt|assistant|driver|maid|secretary)"


def speaker_change(text: str, expected_first: str) -> str | None:
    """The other speaker's name or relation, when someone other than `expected_first` says who they are; else None."""
    low = text.lower()
    exp = (expected_first or "").lower()
    m = re.search(rf"\b(?:this is|it'?s|i'?m|i am|speaking is)\s+(?:\w+,?\s+)?(?:his|her|their|{exp}'?s)\s+({_RELATION})\b", low) or \
        re.search(rf"\b(?:this is|i'?m|i am)\s+(?:his|her|their|{exp}'?s)\s+({_RELATION})\b", low) or \
        re.search(rf"\b(?:his|her|their)\s+({_RELATION})\s+(?:here|speaking)\b", low)
    if m:
        return m.group(1)
    for pat in (r"\b(?:this is|i'?m|i am|my name is|it'?s)\s+([a-z]{3,})\b", r"\b([a-z]{3,})\s+(?:here|speaking)\b"):
        for n in re.finditer(pat, low):
            name = n.group(1)
            if name not in _NOT_NAMES and name != exp and not _NOT_A_NAME.search(name):
                return name
    if re.search(r"\b(will answer|is taking the phone|taking over|hand(ing)? (you|the phone) (over )?to|let me give (you|the phone|it) to|passing (you|the phone) to|my (wife|husband|brother|sister|son|daughter|mother|father) will (talk|speak|answer))\b", low):
        return "someone else"
    return None
