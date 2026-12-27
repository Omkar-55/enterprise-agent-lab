"""The OpenAI-compatible planner loop (OpenRouter / DeepSeek) against the real portal and browser.

A stand-in model replays the tool calls a model would make, reading refs from the tool results it is
given, so the loop, the tool schemas, the approval gate and the outcome tool are all exercised offline.
"""

import json
import re
from pathlib import Path
from types import SimpleNamespace as NS

from conftest import needs_browser
from cua_kit.approval import ApprovalGate
from cua_kit.driver import PlaywrightBrowser
from cua_kit.policies import make_url_policy
from cua_kit.server import serve
from invoice_entry_agent.agent import key_with_llm, portal_record
from invoice_entry_agent.extract import extract_offline, extract_with_llm, validate
from invoice_entry_agent.portal.app import create_app
from invoice_entry_agent.run import portal_session_cookie

SAMPLES = Path(__file__).parents[1] / "sample_invoices"


def _resp(content="", calls=()):
    tool_calls = [NS(id=f"call_{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(calls)]
    return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls or None))], usage=NS(prompt_tokens=100, completion_tokens=20))


class StandInModel:
    """Scripted 'model': decides each turn from the conversation, like a real one would."""

    def __init__(self, record, base):
        self.record, self.base, self.turn = record, base, 0
        self.chat = NS(completions=NS(create=self.create))
        self.seen_tools = None

    def create(self, *, model, messages, tools, tool_choice, **_):
        self.seen_tools = [t["function"]["name"] for t in tools]
        self.turn += 1
        last = messages[-1]["content"] if messages[-1]["role"] == "tool" else ""
        r = self.record
        if self.turn == 1:
            return _resp("Opening the invoice form.", [("navigate", {"url": f"{self.base}/invoices/new"}), ("read_page", {"filter": "interactive"})])
        if self.turn == 2:
            ref = lambda label: re.search(rf'(?:textbox|combobox|button) "{label}[^"]*"[^\n]*\[(ref_\d+)\]', last).group(1)  # noqa: E731
            calls = [
                ("form_input", {"ref": ref("Vendor"), "value": r["vendor_id"]}),
                ("form_input", {"ref": ref("Vendor invoice no"), "value": r["invoice_number"]}),
                ("form_input", {"ref": ref("Invoice date"), "value": r["invoice_date"]}),
                ("form_input", {"ref": ref("PO reference"), "value": r["po_number"]}),
            ]
            for n, line in enumerate(r["lines"], 1):
                calls += [
                    ("form_input", {"ref": ref(f"Line {n} description"), "value": line["description"]}),
                    ("form_input", {"ref": ref(f"Line {n} quantity"), "value": line["quantity"]}),
                    ("form_input", {"ref": ref(f"Line {n} unit price"), "value": line["unit_price"]}),
                ]
            calls += [
                ("form_input", {"ref": ref("Tax amount"), "value": r["tax_amount"]}),
                ("form_input", {"ref": ref("Invoice total"), "value": r["invoice_total"]}),
                ("left_click", {"ref": ref("Validate and review")}),
                ("find", {"query": "Submit for payment button"}),
            ]
            return _resp("", calls)
        if self.turn == 3:
            ref = re.search(r'button "Submit for payment"[^\n]*\[(ref_\d+)\]', last).group(1)
            return _resp("Values match the record. Submitting.", [("left_click", {"ref": ref}), ("get_page_text", {})])
        if self.turn == 4:
            m = re.search(r"Document number:\s*(AP-\d{2}-\d{6})", last)
            if m:
                return _resp("", [("report_outcome", {"status": "posted", "document_number": m.group(1)})])
            return _resp("", [("report_outcome", {"status": "declined_by_approver", "notes": last[:200]})])
        return _resp("Done.")


def _run(mode, chromium_path):
    checked = validate(extract_offline(SAMPLES / "01_brightline_INV-BP-4471.pdf"))
    app = create_app()
    with serve(app) as base:
        gate = ApprovalGate(mode=mode, consequential_actions={"submit-payment"}, guarded_paths=("/invoices/review/",))
        with PlaywrightBrowser(
            allowed_origins=[base], cookies=portal_session_cookie(base, "apclerk", "demo-only-password"),
            executable_path=chromium_path, url_policy=make_url_policy([base]), confirm=gate,
        ) as browser:
            gate.browser = browser
            model = StandInModel(portal_record(checked), base)
            outcome = key_with_llm(browser, base, checked, provider="deepseek", client=model, verbose=False)
    return outcome, app.state.store["posted"], model


@needs_browser
def test_llm_loop_posts_with_approval(chromium_path):
    outcome, posted, model = _run("approve", chromium_path)
    assert outcome.status == "posted" and outcome.document_number == "AP-26-000118"
    assert posted[-1]["total"] == 93692.00
    assert "screenshot" in model.seen_tools  # DeepSeek Flash takes images, so it is offered screenshots
    assert outcome.tokens == {"input": 500, "output": 100}  # 5 model turns


@needs_browser
def test_llm_loop_respects_declined_approval(chromium_path):
    outcome, posted, _ = _run("deny", chromium_path)
    assert outcome.status == "declined_by_approver"
    assert len(posted) == 1


def test_llm_extractor_validates_model_json():
    pdf = SAMPLES / "02_coastal_CCL-0932.pdf"
    good = extract_offline(pdf).model_dump()
    fake = NS(chat=NS(completions=NS(create=lambda **kw: _resp("```json\n" + json.dumps(good) + "\n```"))))
    inv = extract_with_llm(pdf, provider="openrouter", client=fake)
    assert inv.invoice_number == "CCL/26-27/0932" and inv.source_file == pdf.name


def test_screenshot_tool_hidden_for_text_only_models(monkeypatch):
    from cua_kit import llm_agent

    seen = {}

    def create(**kw):
        seen["tools"] = [t["function"]["name"] for t in kw["tools"]]
        return _resp("nothing to do")

    monkeypatch.setenv("LLM_VISION", "0")
    llm_agent.run_llm_agent(browser=None, system="s", task="t", provider="deepseek", client=NS(chat=NS(completions=NS(create=create))), verbose=False)
    assert "screenshot" not in seen["tools"] and "read_page" in seen["tools"]
