"""BM25 over the knowledge base, boosted towards articles tagged with the call's active intents."""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
_STOP = set("a an the and or to of in on for is it i my me we you your our be at this that with have has was are can do from by as not".split())


def _tok(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]+", s.lower()) if w not in _STOP and len(w) > 2]


class KB:
    def __init__(self, articles: list[dict] | None = None, k1: float = 1.4, b: float = 0.75):
        self.docs = articles or yaml.safe_load((ROOT / "kb.yaml").read_text())
        self.toks = [_tok(d["title"] + " " + d["title"] + " " + d["text"]) for d in self.docs]
        self.avg = sum(map(len, self.toks)) / len(self.toks)
        df = Counter(w for t in self.toks for w in set(t))
        n = len(self.docs)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}
        self.k1, self.b = k1, b

    def search(self, query: str, intents: list[str] = (), k: int = 2, min_score: float = 1.0) -> list[dict]:
        q = _tok(query)
        scored = []
        pool = [(d, t) for d, t in zip(self.docs, self.toks) if set(d.get("intents", [])) & set(intents)] if intents else []
        for d, toks in pool or zip(self.docs, self.toks):
            tf = Counter(toks)
            s = sum(self.idf.get(w, 0) * tf[w] * (self.k1 + 1) / (tf[w] + self.k1 * (1 - self.b + self.b * len(toks) / self.avg)) for w in q)
            if set(d.get("intents", [])) & set(intents):
                s += 2.5
            if s >= min_score:
                scored.append((round(s, 2), d))
        scored.sort(key=lambda x: -x[0])
        return [{"id": d["id"], "title": d["title"], "text": d["text"], "score": s} for s, d in scored[:k]]
