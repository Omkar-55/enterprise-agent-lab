"""Deterministic quality gates on the model's draft.

The model writes the SOP; these checks decide whether a human must look
before it is published. Each check returns findings, never raises.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .schemas import SOPDraft
from .video import frame_difference

IMPERATIVE_VERBS = {
    "click", "select", "enter", "type", "open", "choose", "upload", "attach", "review", "check",
    "confirm", "submit", "approve", "reject", "navigate", "go", "search", "scroll", "add", "save",
    "download", "copy", "paste", "verify", "close", "log", "sign", "fill", "set", "tick", "untick",
    "expand", "filter", "sort", "press", "drag", "assign", "comment", "edit", "delete", "create",
}


@dataclass
class Finding:
    severity: str  # "block" | "warn" | "info"
    code: str
    message: str
    step: int | None = None


@dataclass
class QualityReport:
    findings: list[Finding] = field(default_factory=list)

    @property
    def blocking(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "block"]

    @property
    def needs_review(self) -> bool:
        return bool(self.blocking) or any(f.severity == "warn" for f in self.findings)

    @property
    def score(self) -> int:
        """0-100. Starts at 100, -25 per blocker, -7 per warning."""
        s = 100 - 25 * len(self.blocking) - 7 * sum(f.severity == "warn" for f in self.findings)
        return max(0, s)


def check_draft(draft: SOPDraft, duration_s: float, min_confidence: float = 0.6) -> QualityReport:
    r = QualityReport()
    if not draft.steps:
        r.findings.append(Finding("block", "NO_STEPS", "Model returned no steps"))
        return r

    numbers = [s.step_number for s in draft.steps]
    if numbers != list(range(1, len(numbers) + 1)):
        r.findings.append(Finding("warn", "STEP_NUMBERING", f"Step numbers are {numbers}; renumbered on render"))

    prev = -1
    for s in draft.steps:
        if s.seconds > duration_s + 1:
            r.findings.append(Finding("block", "TS_OUT_OF_RANGE",
                                      f"{s.timestamp} is past the end of the video ({duration_s:.0f}s)", s.step_number))
        if s.seconds < prev:
            r.findings.append(Finding("block", "TS_NOT_MONOTONIC",
                                      f"{s.timestamp} comes before the previous step", s.step_number))
        prev = max(prev, s.seconds)

        first = s.action.strip().split(" ", 1)[0].lower().strip(".,:")
        if first not in IMPERATIVE_VERBS:
            r.findings.append(Finding("warn", "NOT_IMPERATIVE",
                                      f"Action should start with a verb: {s.action!r}", s.step_number))
        if not s.expected_result.strip():
            r.findings.append(Finding("warn", "NO_EXPECTED_RESULT", "No expected result to check against", s.step_number))
        if s.confidence < min_confidence:
            r.findings.append(Finding("warn", "LOW_CONFIDENCE",
                                      f"Model confidence {s.confidence:.2f} < {min_confidence}", s.step_number))
        if s.sensitive_data and not s.sensitive_box:
            r.findings.append(Finding("block", "PII_NO_BOX",
                                      "Sensitive data flagged but no box to blur; screenshot withheld", s.step_number))

    if draft.open_questions:
        r.findings.append(Finding("info", "OPEN_QUESTIONS",
                                  f"{len(draft.open_questions)} open question(s) for the process owner"))
    return r


def check_screenshots(shots: dict[int, Path], report: QualityReport, same_threshold: float = 1.0) -> None:
    """Flag consecutive steps whose screenshots are near-identical.

    Two different actions on an identical screen usually means the timestamp
    is wrong (the model pointed at the moment before the change).
    """
    ordered = sorted(shots)
    for a, b in zip(ordered, ordered[1:]):
        diff = frame_difference(shots[a], shots[b])
        if diff < same_threshold:
            report.findings.append(Finding(
                "warn", "SAME_SCREEN",
                f"Steps {a} and {b} have near-identical screenshots (diff {diff:.2f}); check timestamps", b))
