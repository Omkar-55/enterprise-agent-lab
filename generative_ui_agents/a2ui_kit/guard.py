"""A shared check that asks instead of acting when the person's words could flip the meaning.

Every held-out miss that went through unreviewed in these demos had the same shape: the reader
found the right nouns and a verb, and missed a word that changed what was meant.

  negation      "We don't need SSO pinned" read as a pin; "Don't skip the salary lines" read as skip
  exception     "drop everything except SLA alerts" read as dropping SLA alerts
  condition     "Defer the redesign unless design finishes by February" read as a plain defer
  hypothetical  "What if we ended the test today?" read as an instruction
  not_done      "They'll send the signed DPA tomorrow" read as a document in hand
  filter        "checkout results for iOS only" read as the whole test, because iOS isn't a segment it knows

check() looks for those words before a reading is acted on. Each demo turns on the kinds that
matter for it, lists phrases its reader already handles correctly (allow), and for the filter kind
names the filters it does know. When a cue is found, the demo does nothing and asks the person to
say it another way: a few more questions, so that fewer wrong changes go through with nobody asked.
The same check runs in front of the model reader, since it looks at the person's words, not the reading.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

CUES = {
    "negation": r"\b(?:not|never|no longer|anymore|without|none|nothing|[a-z]+n't)(?![a-z])",
    "exception": r"\b(?:except|other than|apart from|all but|everything but|anything but|but not|excluding|besides|but)\b",
    "condition": r"\b(?:unless|only if|provided|as long as|in case|if)\b",
    "hypothetical": r"\b(?:what if|what happens|what would|would it|suppose|supposing|imagine|hypothetically|say we)\b",
    "not_done": (r"\b(?:will|going to|plans? to|planned|promised?|promises|expected|should be|next (?:week|month)|"
                 r"tomorrow|by (?:monday|tuesday|wednesday|thursday|friday|end of)|pending|awaiting|in progress|"
                 r"draft|quote|proposal|bridge letter|expired|lapsed|out of date|missing|[a-z]+'ll)(?![a-z])"),
}
FILTER_WORDS = (r"\b(?:ios|android|iphone|ipad|tablet|web|app users|desktop|mobile|first[- ]time|new|returning|repeat|"
                r"existing|enterprise|smb|premium|free|paid|trial|bots?|internal|staff|employees|india|us|uk|europe|"
                r"region|city|country|metro|tier|only)\b")


@dataclass
class Hold:
    kind: str
    cue: str


def check(text: str, kinds: tuple[str, ...], allow: tuple[str, ...] = (), known_filters: tuple[str, ...] = ()) -> Hold | None:
    """The first cue found among `kinds`, or None. `allow` patterns are removed first."""
    t = " " + re.sub(r"[’`]", "'", text.lower()) + " "
    for pat in allow:
        t = re.sub(pat, " ", t)
    for kind in kinds:
        if kind == "filter":
            if any(re.search(r"\b" + re.escape(k.lower()) + r"\b", t) for k in known_filters):
                continue
            m = re.search(FILTER_WORDS, t)
        else:
            m = re.search(CUES[kind], t)
        if m:
            return Hold(kind, m.group(0).strip())
    return None


WHY = {
    "negation": "has \"{cue}\" in it, which can flip what I'd do",
    "exception": "has \"{cue}\" in it, so it may cover more than one thing",
    "condition": "has a condition (\"{cue}\")",
    "hypothetical": "reads like a question about what would happen (\"{cue}\"), not a change",
    "not_done": "sounds like it hasn't happened yet (\"{cue}\")",
    "filter": "narrows to \"{cue}\", which I can't filter on",
}


def question(hold: Hold, example: str, done: str = "I haven't changed anything") -> str:
    """The reply when a cue is found: say why, change nothing, and show a wording that works."""
    return (f"{done}: your message {WHY[hold.kind].format(cue=hold.cue)}. "
            f"Could you say it as one plain instruction, for example \"{example}\"?")
