"""Human-in-the-loop approval for consequential browser actions.

The SDK calls `confirm` before every member call. Most calls (reading, typing into a draft form) are
safe to run unattended. A few are not: the click that submits a payment, files a ticket, or posts a
message. Those are recognised here by what the target element *is* (its `data-action`, id or label),
not by the member name, because a purchase and a harmless click are both `left_click`.

Modes:
- "ask": print a review packet, save a screenshot, and wait for y/N on the terminal (default for demos)
- "approve": approve automatically and record it (CI, or a pre-approved batch)
- "deny": refuse every consequential action (dry run: the agent does everything except commit)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any, Callable

from anthropic.tools.browser import BetaConfirmContext

from .audit import AuditLog

DEFAULT_CONSEQUENTIAL = re.compile(r"\b(submit|pay|payment|approve|post|file|delete|send|confirm|release)\b", re.IGNORECASE)

ReviewFn = Callable[[Any, str], str]
"""(browser, action description) -> text shown to the human reviewer."""


class ApprovalGate:
    def __init__(
        self,
        *,
        mode: str = "ask",
        audit: AuditLog | None = None,
        consequential_actions: set[str] | None = None,
        label_pattern: re.Pattern[str] = DEFAULT_CONSEQUENTIAL,
        guarded_paths: tuple[str, ...] = (),
        review: ReviewFn | None = None,
        screenshot_dir: Path | None = None,
        ask: Callable[[str], bool] | None = None,
    ) -> None:
        if mode not in ("ask", "approve", "deny"):
            raise ValueError("mode must be ask, approve or deny")
        self.mode = mode
        self.audit = audit or AuditLog(None)
        self.consequential_actions = consequential_actions or set()
        self.label_pattern = label_pattern
        self.guarded_paths = guarded_paths
        self.review = review
        self.screenshot_dir = screenshot_dir
        self._ask = ask or _terminal_ask
        self.browser: Any = None  # set after the browser is built (it needs this gate first)
        self.decisions: list[dict[str, str]] = []

    # -- classification -------------------------------------------------------------------

    def classify(self, context: BetaConfirmContext) -> str | None:
        """Return a human description if this call is consequential, else None."""
        member = context.member
        url = context.tab_url or ""
        if member in ("left_click", "double_click", "middle_click", "triple_click"):
            el = self.browser.element_summary(context.input.target) if self.browser else {}
            action = el.get("action", "")
            label = el.get("text", "") or el.get("id", "")
            if action in self.consequential_actions or (label and self.label_pattern.search(label) and el.get("tag") in ("button", "input", "a")):
                return f'click "{label or action}" on {url}'
        if member == "key" and any(p in url for p in self.guarded_paths):
            if re.search(r"\benter\b|\breturn\b", context.input.text, re.IGNORECASE):
                return f"press {context.input.text!r} on {url}"
        if member == "form_input" and any(p in url for p in self.guarded_paths):
            el = self.browser.element_summary(context.input.target) if self.browser else {}
            if el.get("action") in self.consequential_actions:
                return f"change {el.get('text') or el.get('id')} on {url}"
        return None

    # -- the confirm callable ----------------------------------------------------------------

    def __call__(self, context: BetaConfirmContext) -> bool:
        description = self.classify(context)
        if description is None:
            return True
        packet = self.review(self.browser, description) if (self.review and self.browser) else description
        shot = None
        if self.screenshot_dir and self.browser:
            shot = self.browser.save_screenshot(self.screenshot_dir / f"approval_{len(self.decisions) + 1}.png")
        if self.mode == "approve":
            approved, approver = True, "auto (--approve-all)"
        elif self.mode == "deny":
            approved, approver = False, "auto (--dry-run)"
        else:
            question = f"\n{'=' * 72}\nAPPROVAL NEEDED: the agent wants to {description}\n{'-' * 72}\n{packet}\n"
            if shot:
                question += f"\nScreenshot of the page right now: {shot}\n"
            approved, approver = self._ask(question + "Approve? [y/N] "), "human (terminal)"
        decision = "approved" if approved else "declined"
        self.decisions.append({"action": description, "decision": decision, "approver": approver})
        self.audit.approval(context.member, description, decision, approver)
        print(f"[approval] {decision}: {description} ({approver})", file=sys.stderr)
        return approved


def _terminal_ask(question: str) -> bool:
    try:
        return input(question).strip().lower() in ("y", "yes")
    except EOFError:
        return False
