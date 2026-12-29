"""Run any OpenAI-compatible tool-calling model (OpenRouter, DeepSeek, ...) on the same browser driver.

The model gets plain function tools that mirror the browser toolset's members. Every call is turned
into a toolset member call and sent through the SDK's own pipeline (`browser.tool_result`), so the URL
policy, the approval gate and the audit log apply exactly as they do for Claude's native toolset.

Pages are read as an accessibility outline with element refs, which is cheaper than screenshots and
works even with a text-only model. Models that see images (DeepSeek Flash, the default) also get a
`screenshot` tool; set LLM_VISION=0 for a text-only model.

Providers:
    deepseek    base https://api.deepseek.com       key DEEPSEEK_API_KEY    model DEEPSEEK_MODEL   (default deepseek-flash)
    openrouter  base https://openrouter.ai/api/v1   key OPENROUTER_API_KEY  model OPENROUTER_MODEL (default deepseek/deepseek-v4.1-flash)
"""

from __future__ import annotations

import itertools
import json
import os
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from anthropic.types.beta import BetaToolUseBlock

from .claude_agent import AgentRun

PROVIDERS: dict[str, dict[str, Any]] = {
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "key_env": "OPENROUTER_API_KEY",
        "model_env": "OPENROUTER_MODEL",
        "default_model": "deepseek/deepseek-v4.1-flash",  # pinned: the floating alias may be text-only
        "vision": True,
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com",
        "key_env": "DEEPSEEK_API_KEY",
        "model_env": "DEEPSEEK_MODEL",
        "default_model": "deepseek-flash",
        "vision": True,
    },
}

NOT_EXECUTED = "Not executed: an earlier action in this turn failed."

# What each model call carries. Every call re-sends the whole conversation, so old page outlines and old
# screenshots are paid for again on every later step. These limits keep the newest results whole and cut
# the rest down to a line; LLM_TRIM=0 turns them off (to measure the difference).
KEEP_FULL_RESULTS = int(os.environ.get("LLM_KEEP_RESULTS", "3"))      # newest tool results kept whole
MAX_RESULT_CHARS = int(os.environ.get("LLM_MAX_RESULT_CHARS", "6000"))  # a longer result is cut, with a note
KEEP_IMAGES = int(os.environ.get("LLM_KEEP_IMAGES", "1"))             # newest screenshots kept
SCREENSHOT_TURNS = 2  # ... and only until the model has taken two more turns, by which time the page has moved on
REPEAT_WARN, REPEAT_STOP = 3, 5  # the same call with the same result, in a row
IMAGE_TOKENS = 1100  # assumed cost of one 1280x800 screenshot; providers count images differently
TRIMMED = "[earlier result, trimmed to save tokens: "
_ids = itertools.count(1)

_REF = {"type": "string", "description": "Element reference from read_page or find, e.g. ref_12"}
_TAB = {}

BROWSER_FUNCTIONS: list[dict[str, Any]] = [
    {"name": "navigate", "description": "Open a URL in the current tab, or 'back', 'forward', 'reload'.",
     "parameters": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},
    {"name": "read_page", "description": "Read the page as an outline of elements, each tagged with a ref like [ref_3]. "
     "Use filter 'interactive' for just the controls.",
     "parameters": {"type": "object", "properties": {"filter": {"type": "string", "enum": ["interactive", "all"]}}}},
    {"name": "find", "description": "Find elements matching a short description, e.g. 'invoice total field'.",
     "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "get_page_text", "description": "Read the visible text of the main content (messages, errors, results).",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "left_click", "description": "Click an element by ref.",
     "parameters": {"type": "object", "properties": {"ref": _REF}, "required": ["ref"]}},
    {"name": "form_input", "description": "Set a form field's value by ref: text for inputs, option text or value for drop-downs, true/false for checkboxes.",
     "parameters": {"type": "object", "properties": {"ref": _REF, "value": {"type": "string"}}, "required": ["ref", "value"]}},
    {"name": "type", "description": "Type text at the current keyboard focus.",
     "parameters": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "key", "description": "Press a key or chord, e.g. 'Enter', 'Tab', 'ctrl+a'.",
     "parameters": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "scroll_to", "description": "Scroll an element into view by ref.",
     "parameters": {"type": "object", "properties": {"ref": _REF}, "required": ["ref"]}},
    {"name": "wait", "description": "Wait a number of seconds (max 10) for the page to update.",
     "parameters": {"type": "object", "properties": {"duration": {"type": "number"}}, "required": ["duration"]}},
    {"name": "new_tab", "description": "Open a new tab and make it active.", "parameters": {"type": "object", "properties": {}}},
    {"name": "switch_tab", "description": "Make another open tab active, e.g. tab_1.",
     "parameters": {"type": "object", "properties": {"tab_id": {"type": "string"}}, "required": ["tab_id"]}},
    {"name": "list_tabs", "description": "List open tabs with their ids, titles and URLs.", "parameters": {"type": "object", "properties": {}}},
]
UPLOAD_FUNCTION = {"name": "file_upload", "description": "Attach a local file to a file input (role file) by ref. Only files in "
                   "the upload folder you were given can be attached.",
                   "parameters": {"type": "object", "properties": {"ref": _REF, "path": {"type": "string"}}, "required": ["ref", "path"]}}
SCREENSHOT_FUNCTION = {"name": "screenshot", "description": "Take a screenshot of the viewport.",
                       "parameters": {"type": "object", "properties": {}}}

_XY = {"x": {"type": "integer", "description": "pixels from the left edge of the screenshot"},
       "y": {"type": "integer", "description": "pixels from the top edge of the screenshot"}}
COMPUTER_FUNCTIONS: list[dict[str, Any]] = [
    {"name": "screenshot", "description": "Take a screenshot of the screen.", "parameters": {"type": "object", "properties": {}}},
    {"name": "left_click", "description": "Click at a pixel position on the screen.",
     "parameters": {"type": "object", "properties": _XY, "required": ["x", "y"]}},
    {"name": "type", "description": "Type text at the cursor.",
     "parameters": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "key", "description": "Press a key or chord: Return, Tab, shift+Tab, BackSpace, Delete, F3, F4, F10, F12 ...",
     "parameters": {"type": "object", "properties": {"text": {"type": "string"}, "repeat": {"type": "integer"}}, "required": ["text"]}},
    {"name": "zoom", "description": "Get an enlarged view of a region [x0, y0, x1, y1] to read small text.",
     "parameters": {"type": "object", "properties": {"region": {"type": "array", "items": {"type": "integer"}}}, "required": ["region"]}},
    {"name": "wait", "description": "Wait a number of seconds (max 10).",
     "parameters": {"type": "object", "properties": {"duration": {"type": "number"}}, "required": ["duration"]}},
]


@dataclass
class FunctionTool:
    """A plain (non-browser) tool for the model, such as report_outcome."""

    name: str
    description: str
    parameters: dict[str, Any]
    fn: Callable[..., str]


def _member_input(name: str, args: dict[str, Any], toolset: str = "browser") -> dict[str, Any]:
    if toolset == "computer":
        if name == "left_click":
            return {"coordinate": [int(args["x"]), int(args["y"])]}
        if name == "wait":
            return {"duration": min(float(args.get("duration", 1)), 10.0)}
        return args
    if name in ("left_click", "scroll_to"):
        return {"target": {"type": "ref", "ref": args["ref"]}}
    if name == "form_input":
        value: Any = args.get("value", "")
        if isinstance(value, str) and value.lower() in ("true", "false"):
            value = value.lower() == "true"
        return {"target": {"type": "ref", "ref": args["ref"]}, "value": value}
    if name == "wait":
        return {"duration": min(float(args.get("duration", 1)), 10.0)}
    if name == "file_upload":
        return {"target": {"type": "ref", "ref": args["ref"]}, "paths": [str(args.get("path", ""))]}
    if name == "read_page":
        return {"filter": args["filter"]} if args.get("filter") else {}
    return args


def _trim_on() -> bool:
    return os.environ.get("LLM_TRIM", "1") != "0"


def _cap(text: str) -> str:
    if not _trim_on() or len(text) <= MAX_RESULT_CHARS:
        return text
    return text[:MAX_RESULT_CHARS] + f"\n[... {len(text) - MAX_RESULT_CHARS} more characters cut. Use find, or read_page with filter 'interactive', for a shorter view.]"


def compact_history(messages: list[dict[str, Any]]) -> None:
    """Cut old tool results to their first line and drop all but the newest screenshots, in place.
    The tool messages themselves stay, so every tool call still has its answer."""
    if not _trim_on():
        return
    tool_idx = [i for i, m in enumerate(messages) if m.get("role") == "tool"]
    # the newest page outline stays whole too, so the refs a model is still using don't disappear
    outlines = [i for i in tool_idx if isinstance(messages[i]["content"], str) and "[ref_" in messages[i]["content"]
                and not messages[i]["content"].startswith(TRIMMED)]
    keep = set(tool_idx[-KEEP_FULL_RESULTS:] if KEEP_FULL_RESULTS else []) | set(outlines[-1:])
    for i in (i for i in tool_idx if i not in keep):
        c = messages[i]["content"]
        if isinstance(c, str) and not c.startswith(TRIMMED) and len(c) > 200:
            first = c.strip().splitlines()[0][:160] if c.strip() else ""
            messages[i]["content"] = f"{TRIMMED}{first}]"
    img_idx = [i for i, m in enumerate(messages) if m.get("role") == "user" and isinstance(m.get("content"), list)
               and any(p.get("type") == "image_url" for p in m["content"])]
    last_turns = [i for i, m in enumerate(messages) if m.get("role") == "assistant"][-SCREENSHOT_TURNS:]
    for i in img_idx:
        stale = len(last_turns) == SCREENSHOT_TURNS and i < last_turns[0]  # the model has acted twice since
        if i in (img_idx[:-KEEP_IMAGES] if KEEP_IMAGES else img_idx) or stale:
            messages[i]["content"] = "[earlier screenshot removed to save tokens]"


def estimate_tokens(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> int:
    """A rough count of what one call sends: about 4 characters a token for text and JSON, plus a fixed
    figure per image. Good for comparing settings; the provider's own count is what is billed."""
    chars, images = len(json.dumps(tools)), 0
    for m in messages:
        c = m.get("content")
        if isinstance(c, list):
            for part in c:
                if part.get("type") == "image_url":
                    images += 1
                else:
                    chars += len(part.get("text", ""))
        elif c:
            chars += len(c)
        for tc in m.get("tool_calls") or []:
            chars += len(tc["function"]["name"]) + len(tc["function"].get("arguments") or "")
    return chars // 4 + images * IMAGE_TOKENS


def _log_tokens(est: int, turn: int) -> None:
    path = os.environ.get("CUA_TOKEN_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"turn": turn, "tokens": est, "trim": _trim_on(),
                                "demo": os.environ.get("CUA_TOKEN_TAG", "")}) + "\n")


def run_llm_agent(
    *,
    browser: Any,
    system: str,
    task: str,
    provider: str = "openrouter",
    model: str | None = None,
    extra_tools: list[FunctionTool] | None = None,
    max_steps: int = 40,
    vision: bool | None = None,
    client: Any = None,
    verbose: bool = True,
    toolset: str = "browser",
) -> AgentRun:
    """Drive `browser` (a browser or computer toolset instance) with an OpenAI-compatible model.

    With toolset="computer" the model works from screenshots only, and a fresh screenshot is attached
    after every turn that changed the screen, the way computer use agents are usually run."""
    cfg = PROVIDERS[provider]
    if os.environ.get("LLM_MAX_STEPS"):  # a cap per agent run, for a cheap first live run
        max_steps = min(max_steps, int(os.environ["LLM_MAX_STEPS"]))
    model = model or os.environ.get(cfg["model_env"]) or cfg["default_model"]
    if vision is None:
        env = os.environ.get("LLM_VISION")
        vision = cfg["vision"] if env is None else env == "1"
    if client is None:
        from openai import OpenAI

        key = os.environ.get(cfg["key_env"])
        if not key:
            raise SystemExit(f"Set {cfg['key_env']} (see .env.example) to use the {provider} planner.")
        client = OpenAI(base_url=os.environ.get("LLM_BASE_URL") or cfg["base_url"], api_key=key)  # LLM_BASE_URL: a stand-in, for tests

    extras = {t.name: t for t in (extra_tools or [])}
    if toolset == "computer":
        if not vision:
            raise SystemExit("Computer use works from screenshots: pick a model that accepts images (LLM_VISION=1).")
        functions = COMPUTER_FUNCTIONS
    else:
        functions = BROWSER_FUNCTIONS + ([SCREENSHOT_FUNCTION] if vision else []) + ([UPLOAD_FUNCTION] if getattr(browser, "uploads_enabled", False) else [])
    tools = [{"type": "function", "function": f} for f in functions]
    tools += [{"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.parameters}} for t in extras.values()]

    messages: list[dict[str, Any]] = [{"role": "system", "content": system}, {"role": "user", "content": task}]
    run = AgentRun()
    started = time.monotonic()
    last_sig, repeats = None, 0
    for _ in range(max_steps):
        compact_history(messages)
        est = estimate_tokens(messages, tools)
        run.request_tokens.append(est)
        _log_tokens(est, run.turns + 1)
        resp = client.chat.completions.create(model=model, messages=messages, tools=tools, tool_choice="auto")
        run.turns += 1
        if getattr(resp, "usage", None):
            run.input_tokens += resp.usage.prompt_tokens or 0
            run.output_tokens += resp.usage.completion_tokens or 0
        choices = getattr(resp, "choices", None) or []
        if not choices:
            run.stop_reason = "bad_response"
            _log(verbose, "  model: the answer had no choices; stopping")
            break
        msg = choices[0].message
        calls = list(msg.tool_calls or [])
        messages.append(
            {
                "role": "assistant",
                "content": msg.content or "",
                **({"tool_calls": [{"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}} for c in calls]} if calls else {}),
            }
        )
        if msg.content and msg.content.strip():
            run.final_text = msg.content
            _log(verbose, f"  model: {msg.content.strip()[:400]}")
        if not calls:
            break
        failed = False
        images: list[str] = []
        for c in calls:
            run.tool_calls += 1
            name = c.function.name
            if failed:
                messages.append({"role": "tool", "tool_call_id": c.id, "content": NOT_EXECUTED})
                continue
            try:
                args = json.loads(c.function.arguments or "{}")
            except json.JSONDecodeError:
                failed = True
                messages.append({"role": "tool", "tool_call_id": c.id, "content": "Error: arguments were not valid JSON."})
                continue
            _log(verbose, f"  → {name} {json.dumps(args)[:140]}")
            if name in extras:
                try:
                    content = extras[name].fn(**args)
                except TypeError as exc:
                    content, failed = f"Error: {exc}", True
                messages.append({"role": "tool", "tool_call_id": c.id, "content": content})
                continue
            if name not in {f["name"] for f in functions}:
                failed = True
                messages.append({"role": "tool", "tool_call_id": c.id, "content": f"Error: unknown tool {name}."})
                continue
            if not isinstance(args, dict):
                failed = True
                messages.append({"role": "tool", "tool_call_id": c.id, "content": "Error: arguments must be a JSON object."})
                continue
            try:
                member_input = _member_input(name, args, toolset)
            except (KeyError, TypeError, ValueError) as exc:
                failed = True
                messages.append({"role": "tool", "tool_call_id": c.id, "content": f"Error: {name} is missing or has a bad argument ({exc})."})
                continue
            block = BetaToolUseBlock(id=f"toolu_llm_{next(_ids):05d}", name=name, input=member_input,
                                     type="tool_use", toolset_name=toolset)
            result = browser.tool_result(block)
            text, imgs = _flatten(result)
            images += imgs
            failed = bool(result.get("is_error"))
            content = ("Error: " if failed and not text.startswith("Error") else "") + _cap(text)
            sig = (name, json.dumps(args, sort_keys=True), content[:2000])
            repeats = repeats + 1 if sig == last_sig else 1
            last_sig = sig
            if repeats >= REPEAT_STOP:
                run.stop_reason = "repeating"
            elif repeats >= REPEAT_WARN and name not in ("read_page", "find", "screenshot", "get_page_text"):
                content += (f"\n[Note: this action has now given the same result {repeats} times in a row. "
                            "Try something else, or stop and say what is blocking you.]")
            messages.append({"role": "tool", "tool_call_id": c.id, "content": content})
        acted = any(c.function.name not in ("screenshot", "zoom", *extras) for c in calls)
        if toolset == "computer" and acted and not failed and not images:
            shot = browser.tool_result(BetaToolUseBlock(id=f"toolu_llm_{next(_ids):05d}", name="screenshot", input={},
                                                        type="tool_use", toolset_name="computer"))
            images += _flatten(shot)[1]
        if images and vision:
            messages.append({"role": "user", "content": [{"type": "text", "text": "Screenshot after your last actions:"}]
                             + [{"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b}"}} for b in images[-1:]]})
        if run.stop_reason == "repeating":
            _log(verbose, f"  stopped: the same action gave the same result {REPEAT_STOP} times in a row")
            break
    run.seconds = round(time.monotonic() - started, 1)
    if run.stop_reason is None:
        run.stop_reason = "end_turn" if run.turns < max_steps else "max_steps"
    return run


def _flatten(result: dict[str, Any]) -> tuple[str, list[str]]:
    content = result.get("content")
    if isinstance(content, str):
        return content, []
    texts, images = [], []
    for block in content or []:
        kind = block.get("type")
        if kind == "text":
            texts.append(block["text"])
        elif kind == "image":
            images.append(block["source"]["data"])
            texts.append("[screenshot attached below]")
        elif kind == "browser_state":
            tabs = block.get("tabs") or []
            active = next((t for t in tabs if t.get("active")), None)
            if len(tabs) > 1:
                texts.append("(open tabs: " + "; ".join(f"{t['tab_id']}{' [active]' if t.get('active') else ''} {t.get('title', '')} {t.get('url', '')}" for t in tabs) + ")")
            elif active:
                texts.append(f"(current page: {active.get('title', '')} {active.get('url', '')})")
    return "\n".join(texts) or "Done.", images


def _log(verbose: bool, line: str) -> None:
    if verbose:
        print(line, file=sys.stderr)
