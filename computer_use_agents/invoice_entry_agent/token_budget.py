"""How many tokens each model step sends, with and without the history cuts in cua_kit/llm_agent.py.

    python -m invoice_entry_agent.token_budget          # writes docs/token_budget.md

A real model on this portal takes one or two actions per turn, looks at a screenshot now and then, and
re-reads the page when it changes, so a single invoice runs to about 20 model calls. Every call re-sends
the whole conversation. This runs a stand-in model that works that way, through the real OpenAI client
and the real browser, twice: once with every earlier result kept (LLM_TRIM=0) and once with the cuts on.
Both runs must post the invoice with the right total; the token counts are the request sizes the planner
estimated (about 4 characters a token, and an assumed 1,100 tokens a screenshot). It makes no paid call.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
from pathlib import Path

from openai import OpenAI

from cua_kit import llm_agent
from cua_kit.approval import ApprovalGate
from cua_kit.driver import PlaywrightBrowser
from cua_kit.policies import make_url_policy
from cua_kit.server import serve
from cua_kit.standin_model import StandInModel, call, last_tool_text

from .agent import key_with_llm, portal_record
from .extract import extract_offline, validate
from .portal.app import create_app
from .run import portal_session_cookie

HERE = Path(__file__).parent
SAMPLE = HERE / "sample_invoices" / "01_brightline_INV-BP-4471.pdf"
PRICE_IN, PRICE_OUT = 0.30, 1.20  # USD per 1M tokens, DeepSeek Flash list price (cache miss), Dec 2026


def _newest_outline(messages: list[dict]) -> str:
    for m in reversed(messages):
        if m.get("role") == "tool" and "[ref_" in (m.get("content") or ""):
            return m["content"]
    return ""


def _ref(page: str, label: str) -> str:
    return re.search(rf'(?:textbox|combobox|button) "{re.escape(label)}[^"]*"[^\n]*\[(ref_\d+)\]', page).group(1)


def stepwise_turns(record: dict, base: str) -> list:
    """One field per turn, a screenshot every fourth turn, as a cautious real model works."""
    fields = [("Vendor", record["vendor_id"]), ("Vendor invoice no", record["invoice_number"]),
              ("Invoice date", record["invoice_date"]), ("PO reference", record["po_number"])]
    for n, line in enumerate(record["lines"], 1):
        fields += [(f"Line {n} description", line["description"]), (f"Line {n} quantity", line["quantity"]),
                   (f"Line {n} unit price", line["unit_price"])]
    fields += [("Tax amount", record["tax_amount"]), ("Invoice total", record["invoice_total"])]

    def submit(m):
        found = re.search(r'button "Submit for payment"[^\n]*\[(ref_\d+)\]', _newest_outline(m))
        if not found:  # the portal refused the form; say why, as the system prompt asks
            code = re.search(r"E\d{3}[^\n\"]*", _newest_outline(m))
            return {"content": "", "tool_calls": [call("report_outcome", {"status": "rejected_by_portal", "notes": code.group(0) if code else "rejected"})]}
        return {"content": "Submitting.", "tool_calls": [call("left_click", {"ref": found.group(1)})]}

    turns = [lambda m: {"content": "Opening the form.", "tool_calls": [call("navigate", {"url": f"{base}/invoices/new"}),
                                                                       call("read_page", {"filter": "all"})]}]
    for k, (label, value) in enumerate(fields):
        def fill(m, label=label, value=value, k=k):
            calls = [call("form_input", {"ref": _ref(_newest_outline(m), label), "value": value})]
            if k % 4 == 3:
                calls.append(call("screenshot", {}))
            return {"content": f"Entering {label}.", "tool_calls": calls}
        turns.append(fill)
    turns += [
        lambda m: {"content": "Checking the form.", "tool_calls": [call("left_click", {"ref": _ref(_newest_outline(m), "Validate and review")})]},
        lambda m: {"content": "", "tool_calls": [call("read_page", {"filter": "all"}), call("screenshot", {})]},
        submit,
        lambda m: {"content": "", "tool_calls": [call("get_page_text", {})]},
        lambda m: {"content": "", "tool_calls": [call("report_outcome", {"status": "posted", "document_number": re.search(r"AP-\d{2}-\d{6}", last_tool_text(m)).group(0)})]},
    ]
    def once(fn):  # after reporting, a model has nothing left to do
        return lambda m: {"content": "Done."} if '"report_outcome"' in json.dumps([x.get("tool_calls") for x in m]) else fn(m)
    return [once(t) for t in turns]


def run_once(trim: bool, chromium_path: str | None = None) -> dict:
    os.environ["LLM_TRIM"] = "1" if trim else "0"
    checked = validate(extract_offline(SAMPLE))
    app = create_app()
    with serve(app) as base:
        steps = stepwise_turns(portal_record(checked), base)

        def decide(messages, tools):
            n = sum(1 for m in messages if m["role"] == "assistant")
            return steps[n](messages) if n < len(steps) else {"content": "Done."}

        gate = ApprovalGate(mode="approve", consequential_actions={"submit-payment"}, guarded_paths=("/invoices/review/",))
        sizes: list[int] = []
        real = llm_agent.estimate_tokens

        def spy(messages, tools):
            sizes.append(real(messages, tools))
            return sizes[-1]

        llm_agent.estimate_tokens = spy
        try:
            with StandInModel(decide) as srv, PlaywrightBrowser(
                allowed_origins=[base], cookies=portal_session_cookie(base, "apclerk", "demo-only-password"),
                executable_path=chromium_path or os.environ.get("CHROMIUM_EXECUTABLE"), url_policy=make_url_policy([base]), confirm=gate,
            ) as browser:
                gate.browser = browser
                client = OpenAI(base_url=srv.url, api_key="not-a-real-key", max_retries=0)
                outcome = key_with_llm(browser, base, checked, provider="deepseek", client=client, verbose=False)
        finally:
            llm_agent.estimate_tokens = real
            os.environ.pop("LLM_TRIM", None)
    posted = app.state.store["posted"]
    return {"trim": trim, "status": outcome.status, "total_ok": len(posted) == 2 and posted[-1]["total"] == float(portal_record(checked)["invoice_total"]),
            "posted": len(posted), "calls": len(sizes), "sizes": sizes, "sum": sum(sizes),
            "mean": round(statistics.mean(sizes)) if sizes else 0, "last": sizes[-1] if sizes else 0}


def report(before: dict, after: dict) -> str:
    cut = 1 - after["sum"] / before["sum"]
    rows = "\n".join(f"| {i + 1} | {b:,} | {a:,} |" for i, (b, a) in enumerate(zip(before["sizes"], after["sizes"])))
    cost = lambda r: r["sum"] * PRICE_IN / 1e6  # noqa: E731
    return f"""# Tokens per model step, invoice entry

`python -m invoice_entry_agent.token_budget` · a stand-in model through the real OpenAI client, no paid calls

One invoice keyed the way a cautious model works: one field per turn, a screenshot every fourth turn, a fresh
read of the page after it changes. Every model call re-sends the whole conversation, so old page outlines and
screenshots are paid for again on each later step. The cuts keep the newest three results and the newest page
outline whole, cut older results to their first line, keep only the newest screenshot (and drop it once the
model has taken two more turns) and cap a single result
at 6,000 characters.

| | Every result kept | With the cuts |
|---|---|---|
| Model calls | {before['calls']} | {after['calls']} |
| Invoice posted with the right total | {'yes' if before['status'] == 'posted' and before['total_ok'] else 'no'} | {'yes' if after['status'] == 'posted' and after['total_ok'] else 'no'} |
| Tokens sent, whole run | {before['sum']:,} | {after['sum']:,} |
| Tokens per call, average | {before['mean']:,} | {after['mean']:,} |
| Tokens in the last call | {before['last']:,} | {after['last']:,} |
| Input cost at DeepSeek Flash's list price | ${cost(before):.4f} | ${cost(after):.4f} |

The cuts send {cut:.0%} fewer input tokens on this run. Token counts are the planner's own estimate (about 4
characters a token, plus an assumed 1,100 tokens a screenshot); the provider's count is what is billed.
The stand-in finds the same buttons either way, which shows that the refs it needs survive the cuts. It says
nothing about whether a real model reasons as well with a shorter history; the first live run checks that.

<details><summary>Tokens sent at each call</summary>

| Call | Every result kept | With the cuts |
|---|---|---|
{rows}

</details>
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(HERE / "docs" / "token_budget.md"))
    args = ap.parse_args(argv)
    before, after = run_once(False), run_once(True)
    text = report(before, after)
    Path(args.out).write_text(text, encoding="utf-8")
    print(text.split("\n\n")[3] if "\n\n" in text else text)
    print(f"cut {1 - after['sum'] / before['sum']:.0%}; wrote {args.out}")
    return 0 if after["status"] == "posted" and after["total_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
