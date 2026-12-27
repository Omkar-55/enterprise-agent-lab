"""Compare a generated SOP against a golden (human-written) step list.

Metrics a process-excellence lead would actually ask for:
- step_recall: share of golden steps the agent found (matched by time window + keyword overlap)
- step_precision: share of agent steps that match a golden step (no hallucinated steps)
- timestamp_mae_s: mean absolute timestamp error on matched steps
- pii_recall: share of golden PII moments the model itself flagged
- pii_redaction_recall: share of golden PII moments whose published screenshot is blurred
  (model flags plus sticky redaction). This is the number compliance cares about.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .schemas import SOPDraft, ts_to_seconds

_WORD = re.compile(r"[a-z0-9]+")
_STOP = {"the", "a", "an", "to", "on", "in", "of", "and", "for", "field", "button", "click", "enter", "select"}


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP}


def evaluate(draft: SOPDraft, golden_path: str | Path, window_s: int = 3,
             redacted_steps: set[int] | None = None) -> dict:
    golden = json.loads(Path(golden_path).read_text())["steps"]
    used: set[int] = set()
    matches: list[tuple[dict, int]] = []
    for g in golden:
        gs = ts_to_seconds(g["timestamp"])
        gw = _words(g["action"] + " " + g.get("ui_element", ""))
        best, best_score = None, 0.0
        for i, s in enumerate(draft.steps):
            if i in used or abs(s.seconds - gs) > window_s:
                continue
            sw = _words(s.action + " " + s.ui_element)
            overlap = len(gw & sw) / max(1, len(gw))
            if overlap > best_score:
                best, best_score = i, overlap
        if best is not None and best_score >= 0.34:
            used.add(best)
            matches.append((g, best))

    pii_golden = [g for g in golden if g.get("sensitive_data")]
    pii_hit = [g for g, i in matches if g.get("sensitive_data") and draft.steps[i].sensitive_data]
    pii_blurred = [g for g, i in matches if g.get("sensitive_data") and (i + 1) in (redacted_steps or set())]
    mae = (sum(abs(draft.steps[i].seconds - ts_to_seconds(g["timestamp"])) for g, i in matches) / len(matches)
           if matches else None)
    return {
        "golden_steps": len(golden),
        "agent_steps": len(draft.steps),
        "matched": len(matches),
        "step_recall": round(len(matches) / len(golden), 3) if golden else None,
        "step_precision": round(len(matches) / len(draft.steps), 3) if draft.steps else None,
        "timestamp_mae_s": round(mae, 2) if mae is not None else None,
        "pii_recall": round(len(pii_hit) / len(pii_golden), 3) if pii_golden else None,
        "pii_redaction_recall": round(len(pii_blurred) / len(pii_golden), 3) if pii_golden and redacted_steps is not None else None,
        "missed_golden_steps": [g["action"] for g in golden if g not in [m[0] for m in matches]],
    }
