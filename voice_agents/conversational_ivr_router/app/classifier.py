"""Intent classifiers for the router.

NaiveBayesClassifier learns from taxonomy examples only (pure Python, no key, milliseconds).
LLMClassifier asks an OpenAI-compatible model to pick an intent and say how sure it is.
Both return the same shape so the router and the evals can swap them.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from .llm import load_config, make_client

_STOP = {"i", "my", "the", "a", "an", "is", "it", "to", "and", "of", "me", "please", "can", "you", "for", "this",
         "in", "on", "at", "do", "be", "with", "that", "hai", "hi", "hello", "yes", "so", "am", "are", "was", "want"}
# Normalise common speech-to-text and Hinglish variants before counting words.
_SYNONYMS = {
    "wi-fi": "wifi", "wi fi": "wifi", "net": "internet", "broadband": "internet", "connection's": "connection",
    "engineer": "technician", "installer": "technician", "agent": "human", "executive": "human", "person": "human",
    "someone": "human", "representative": "human", "operator": "human", "disconnect": "cancel", "terminate": "cancel",
    "close": "cancel", "band": "cancel", "shifting": "shift", "moving": "shift", "relocate": "shift", "transfer": "shift",
    "zyada": "high", "kat": "deducted", "deduct": "deducted", "sparking": "spark", "sparks": "spark", "wires": "wire",
    "cables": "cable", "buffering": "slow", "lagging": "slow", "dropping": "unstable", "down": "notworking",
    "nahi": "not", "chal": "working", "working": "working",
}


def tokens(text: str) -> list[str]:
    t = text.lower()
    for a, b in _SYNONYMS.items():
        t = re.sub(rf"\b{re.escape(a)}\b", b, t)
    words = [w for w in re.findall(r"[a-z0-9]+", t) if w not in _STOP]
    return words + [f"{a}_{b}" for a, b in zip(words, words[1:])]


@dataclass
class Prediction:
    intent: str
    confidence: float
    ranked: list[tuple[str, float]]  # top 3
    source: str


class NaiveBayesClassifier:
    name = "naive_bayes"

    def __init__(self, taxonomy: dict, alpha: float = 0.5, temperature: float = 1.0):
        self.alpha = alpha
        self.temperature = temperature  # softens over-confident NB posteriors so the threshold means something
        self.counts: dict[str, Counter] = defaultdict(Counter)
        self.docs: Counter = Counter()
        for intent, spec in taxonomy["intents"].items():
            for ex in spec["examples"]:
                self.counts[intent].update(tokens(ex))
                self.docs[intent] += 1
        self.vocab = {w for c in self.counts.values() for w in c}
        self.total_docs = sum(self.docs.values())

    def predict(self, text: str) -> Prediction:
        toks = [w for w in tokens(text) if w in self.vocab]
        scores = {}
        for intent, c in self.counts.items():
            denom = sum(c.values()) + self.alpha * len(self.vocab)
            lp = math.log(self.docs[intent] / self.total_docs)
            lp += sum(math.log((c[w] + self.alpha) / denom) for w in toks)
            scores[intent] = lp * self.temperature
        if not toks:  # nothing we recognise: low confidence across the board
            return Prediction("out_of_scope", 0.0, [("out_of_scope", 0.0)], self.name)
        m = max(scores.values())
        exp = {k: math.exp(v - m) for k, v in scores.items()}
        z = sum(exp.values())
        ranked = sorted(((k, v / z) for k, v in exp.items()), key=lambda kv: -kv[1])[:3]
        return Prediction(ranked[0][0], round(ranked[0][1], 3), [(k, round(v, 3)) for k, v in ranked], self.name)


PROMPT = """You route calls for {company}, a broadband and mobile provider. Classify the caller's words into exactly
one intent from this list, or out_of_scope. The words come from speech-to-text and may be messy or in Hinglish.

{intents}

Caller said: "{text}"

Reply with JSON only: {{"intent": "<id>", "confidence": <0.0-1.0>, "runner_up": "<id>"}}
Confidence is how sure you are this is the one right queue. Use below 0.5 when two intents are equally plausible."""


class LLMClassifier:
    name = "llm"

    def __init__(self, taxonomy: dict, provider: str | None = None):
        self.taxonomy = taxonomy
        self.cfg = load_config(provider)
        self.client = make_client(self.cfg)
        self.model = self.cfg.model
        self.intent_text = "\n".join(f"- {k}: {v['label']}. e.g. \"{v['examples'][0]}\"" for k, v in taxonomy["intents"].items())

    def predict(self, text: str) -> Prediction:
        resp = self.client.chat.completions.create(
            model=self.model, temperature=0, max_tokens=120, response_format={"type": "json_object"},
            messages=[{"role": "user", "content": PROMPT.format(company=self.taxonomy["company"], intents=self.intent_text, text=text)}],
            extra_body=self.cfg.extra_body or None,
        )
        raw = resp.choices[0].message.content or "{}"
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            m = re.search(r"\{.*\}", raw, re.S)
            data = json.loads(m.group(0)) if m else {}
        intent = data.get("intent") if data.get("intent") in self.taxonomy["intents"] else "out_of_scope"
        try:
            conf = max(0.0, min(1.0, float(data.get("confidence", 0.0))))
        except (TypeError, ValueError):
            conf = 0.0
        if data.get("intent") not in self.taxonomy["intents"]:
            conf = 0.0  # an invented intent is treated as "not sure", never routed
        runner = data.get("runner_up") if data.get("runner_up") in self.taxonomy["intents"] else None
        ranked = [(intent, conf)] + ([(runner, round(1 - conf, 3))] if runner and runner != intent else [])
        return Prediction(intent, conf, ranked, self.name)


def make_classifier(taxonomy: dict, kind: str | None = None):
    import os

    from .llm import detect_provider

    kind = (kind or os.getenv("CLASSIFIER", "auto")).lower()
    if kind == "auto":
        kind = "llm" if detect_provider() else "naive_bayes"
    return LLMClassifier(taxonomy) if kind == "llm" else NaiveBayesClassifier(taxonomy)
