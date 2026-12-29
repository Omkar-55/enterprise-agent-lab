"""An offline planner that drives the toolset with hand-written steps.

It sends the *same* member calls Claude would send, through the SDK's own `tool_result` path, so the
driver, the URL policy, the approval gate and the audit log all run for real. Use it to run the demos
and the tests without an API key, and as a baseline to compare the model against (steps, time, errors).
"""

from __future__ import annotations

import itertools
import re
from typing import Any

from anthropic.types.beta import BetaToolUseBlock

from .faults import RECOVERY_LOG

_ids = itertools.count(1)


class StepFailed(RuntimeError):
    pass


class _Logged(list):
    """A list of recoveries that also feeds the process-wide log an eval reads."""

    def append(self, item: str) -> None:
        super().append(item)
        RECOVERY_LOG.append(item)


_DISMISS = re.compile(r"^(dismiss|close|got it|ok|okay|not now|no thanks|continue)$", re.IGNORECASE)
_WORD = re.compile(r"[a-z0-9]+")
# Never retry a refusal (a guard or a person said no), a blocked address, or an expired session (the caller restarts).
_NO_RETRY = re.compile(r"did not grant permission|refused|blocked:|session had expired|outside the allowed", re.IGNORECASE)


class ScriptedPlanner:
    """Hand-written steps, with the recoveries a careful operator would make:

    - a notice over the page (a dialog with Dismiss / Close / Got it) is dismissed, then the step is retried;
    - a page that hasn't finished loading gets a short wait and one retry;
    - a control whose label changed is found by its words (a "healed" locator) when the exact label is gone.

    Every recovery is recorded in `recoveries`, so an eval can count them. Session expiry is not handled here:
    the driver renews the session and the caller restarts the item (a half-filled form is gone)."""

    def __init__(self, browser: Any, toolset_name: str = "browser", recover: bool = True) -> None:
        self.browser = browser
        self.toolset_name = toolset_name
        self.calls = 0
        self.recover = recover
        self.recoveries: list[str] = _Logged()

    def call(self, name: str, **input: Any) -> dict[str, Any]:
        block = BetaToolUseBlock(id=f"toolu_scripted_{next(_ids):04d}", name=name, input=input, type="tool_use", toolset_name=self.toolset_name)
        self.calls += 1
        return self.browser.tool_result(block)

    def must(self, name: str, **input: Any) -> str:
        before = self._url()
        result = self.call(name, **input)
        text = result_text(result)
        if result.get("is_error") and name == "left_click" and self.recover and "Timeout" in text:
            # A click that started a slow page load can time out after it worked: if the page moved on, it did.
            for _ in range(4):
                if self._url() != before:
                    self.recoveries.append("click timed out but the page had moved on; waited for it")
                    self.call("wait", duration=3)
                    return "Clicked; the next page was slow to load."
                self.call("wait", duration=2)
        if result.get("is_error") and self.recover and not _NO_RETRY.search(text):
            if self._dismiss_notice():
                self.recoveries.append(f"dismissed a notice, retried {name}")
                result = self.call(name, **input)
            elif name not in ("navigate",):
                self.call("wait", duration=3)
                self.recoveries.append(f"waited, retried {name}")
                result = self.call(name, **input)
            text = result_text(result)
        if result.get("is_error"):
            raise StepFailed(f"{name} failed: {text}")
        return text

    def _url(self) -> str:
        try:
            return self.browser.page.url
        except Exception:
            return ""

    def _dismiss_notice(self) -> bool:
        page = result_text(self.call("read_page", filter="interactive"))
        rx = re.compile(r'^\s*button "(?P<name>[^"]*)".*\[(?P<ref>ref_\d+)\]', re.MULTILINE)
        for m in rx.finditer(page):
            if _DISMISS.match(m.group("name").strip()):
                return not self.call("left_click", target=self.target(m.group("ref"))).get("is_error")
        return False

    def ref(self, role: str, name_pattern: str, page_text: str | None = None, _reread: bool = False) -> str:
        """Find the ref of the first element with this role whose accessible name matches."""
        # A fresh read covers the whole page ("all"): the interactive filter only sees the viewport of a long form.
        text = page_text if page_text is not None else self.must("read_page", filter="all" if _reread else "interactive")
        rx = re.compile(rf'^\s*{re.escape(role)} "(?P<name>[^"]*)".*\[(?P<ref>ref_\d+)\]', re.MULTILINE)
        found = list(rx.finditer(text))
        for m in found:
            if re.search(name_pattern, m.group("name"), re.IGNORECASE):
                return m.group("ref")
        if page_text is not None and self.recover:
            # The page may have changed since it was read (a slow load, a dismissed notice): read it again.
            return self.ref(role, name_pattern, None, _reread=True)
        healed = self._heal(role, name_pattern, found)
        if healed:
            return healed
        raise StepFailed(f'no {role} matching /{name_pattern}/ on the page')

    def _heal(self, role: str, name_pattern: str, found: list) -> str | None:
        """Pick the control of the same role whose label shares most words with the pattern's words."""
        if not self.recover or not found:
            return None
        want = set(_WORD.findall(re.sub(r"\\.|[\^$()\[\]?*+|{}]", " ", name_pattern.lower()))) - {"s", "d"}
        if not want or any(ch.isdigit() for w in want for ch in w):
            return None  # never guess between records (SKUs, IDs, emails): only plain labels are healed
        scored = []
        for m in found:
            have = set(_WORD.findall(m.group("name").lower()))
            if not have:
                continue
            # Share of the wanted words the label still has, then closeness overall as the tie-break.
            scored.append((len(want & have) / len(want), len(want & have) / len(want | have), m.group("name"), m.group("ref")))
        if not scored:
            return None
        scored.sort(reverse=True)
        best = scored[0]
        if best[0] >= 0.6 and (len(scored) == 1 or scored[1][:2] < best[:2]):
            self.recoveries.append(f'healed locator: {role} /{name_pattern}/ -> "{best[2]}"')
            return best[3]
        return None

    @staticmethod
    def target(ref: str) -> dict[str, str]:
        return {"type": "ref", "ref": ref}


def submit_once(bot: ScriptedPlanner, attempt: Any, landed: Any, label: str, before_retry: Any = None) -> str:
    """Run a step that changes another system (submit, merge, publish, send). If the session runs out during it, the
    change may or may not have gone through, so ask `landed()` (a look-up in that system) before trying again, once.

    Returns "done" or "done (confirmed after the session expired)"; raises StepFailed when it can't be done.
    `before_retry` resets whatever the caller tracks (e.g. an approval gate's "already decided") before the redo."""
    for n in (1, 2):
        try:
            attempt()
            return "done"
        except StepFailed as exc:
            if "session had expired" not in str(exc) or n == 2:
                raise
            if landed():
                bot.recoveries.append(f"session expired during {label}; the system shows it done, so it was not redone")
                return "done (confirmed after the session expired)"
            bot.recoveries.append(f"session expired during {label}; the system shows it not done, so it was redone")
            if before_retry:
                before_retry()
    raise StepFailed(label)


def result_text(result: dict[str, Any]) -> str:
    content = result.get("content")
    if isinstance(content, str):
        return content
    parts = []
    for block in content or []:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(block["text"])
    return "\n".join(parts)
