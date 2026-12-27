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

_ids = itertools.count(1)


class StepFailed(RuntimeError):
    pass


class ScriptedPlanner:
    def __init__(self, browser: Any, toolset_name: str = "browser") -> None:
        self.browser = browser
        self.toolset_name = toolset_name
        self.calls = 0

    def call(self, name: str, **input: Any) -> dict[str, Any]:
        block = BetaToolUseBlock(id=f"toolu_scripted_{next(_ids):04d}", name=name, input=input, type="tool_use", toolset_name=self.toolset_name)
        self.calls += 1
        return self.browser.tool_result(block)

    def must(self, name: str, **input: Any) -> str:
        result = self.call(name, **input)
        text = result_text(result)
        if result.get("is_error"):
            raise StepFailed(f"{name} failed: {text}")
        return text

    def ref(self, role: str, name_pattern: str, page_text: str | None = None) -> str:
        """Find the ref of the first element with this role whose accessible name matches."""
        text = page_text if page_text is not None else self.must("read_page", filter="interactive")
        rx = re.compile(rf'^\s*{re.escape(role)} "(?P<name>[^"]*)".*\[(?P<ref>ref_\d+)\]', re.MULTILINE)
        for m in rx.finditer(text):
            if re.search(name_pattern, m.group("name"), re.IGNORECASE):
                return m.group("ref")
        raise StepFailed(f'no {role} matching /{name_pattern}/ on the page')

    @staticmethod
    def target(ref: str) -> dict[str, str]:
        return {"type": "ref", "ref": ref}


def result_text(result: dict[str, Any]) -> str:
    content = result.get("content")
    if isinstance(content, str):
        return content
    parts = []
    for block in content or []:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(block["text"])
    return "\n".join(parts)
