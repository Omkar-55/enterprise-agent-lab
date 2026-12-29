"""Step 1 of the pipeline: read invoice PDFs into a typed record, then check them before any keying.

Three extractors share one schema:
- `extract_with_claude`: sends the PDF to Claude and gets back a validated `Invoice` (structured outputs).
  Works on any layout.
- `extract_with_llm`: the same through OpenRouter or DeepSeek (OpenAI-compatible), from the PDF's text layer.
- `extract_offline`: a rule-based parser for the sample layouts in this folder, so the demo and tests run
  without an API key. It is the kind of brittle template parser that AP teams maintain today.

`validate` is deliberately boring code, not a model: arithmetic, required fields and vendor master
lookup decide whether an invoice may be keyed at all. Anything that fails goes to a human exception queue.
"""

from __future__ import annotations

import base64
import re
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

from .portal.data import VENDORS


class LineItem(BaseModel):
    description: str
    quantity: float
    unit_price: float
    amount: float


class Invoice(BaseModel):
    vendor_name: str
    vendor_tax_id: str = Field(description="GSTIN / tax registration number of the vendor (the seller), not the buyer")
    invoice_number: str
    invoice_date: str = Field(description="ISO format YYYY-MM-DD")
    po_number: str | None = None
    currency: str = "INR"
    lines: list[LineItem]
    tax_amount: float
    total: float
    source_file: str = ""


class Checked(BaseModel):
    invoice: Invoice
    vendor_id: str | None
    issues: list[str]

    @property
    def ok(self) -> bool:
        return not self.issues


# ----------------------------------------------------------------------------- Claude extractor

EXTRACTION_PROMPT = """Extract this vendor invoice for accounts payable entry.
Rules:
- The vendor is the seller who issued the invoice. Ignore the bill-to party (the buyer) and its GSTIN.
- Copy numbers exactly as printed. Do not fix arithmetic; a mismatch is for a human to review.
- invoice_date in YYYY-MM-DD.
- One entry in lines per printed line item, with quantity, unit price and line amount as printed.
- tax_amount is the total tax (GST/IGST/CGST+SGST); total is the amount due as printed."""


def extract_with_claude(pdf: Path, model: str = "claude-opus-5-6") -> Invoice:
    import anthropic

    client = anthropic.Anthropic()
    data = base64.standard_b64encode(pdf.read_bytes()).decode()
    response = client.messages.parse(
        model=model,
        max_tokens=16000,
        output_config={"effort": "low"},
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}},
                    {"type": "text", "text": EXTRACTION_PROMPT},
                ],
            }
        ],
        output_format=Invoice,
    )
    if response.stop_reason != "end_turn" or response.parsed_output is None:
        raise RuntimeError(f"extraction of {pdf.name} returned no usable output ({response.stop_reason})")
    invoice = response.parsed_output
    invoice.source_file = pdf.name
    return invoice


def extract_with_llm(pdf: Path, provider: str = "openrouter", model: str | None = None, client=None) -> Invoice:
    """Same job through an OpenAI-compatible model (OpenRouter or DeepSeek). Sends the PDF's text layer,
    so it also works with text-only models; scanned PDFs need the Claude extractor or an OCR step."""
    import json
    import os

    from cua_kit.llm_agent import PROVIDERS

    cfg = PROVIDERS[provider]
    if client is None:
        from openai import OpenAI

        key = os.environ.get(cfg["key_env"])
        if not key:
            raise SystemExit(f"Set {cfg['key_env']} to use the {provider} extractor.")
        client = OpenAI(base_url=cfg["base_url"], api_key=key)
    model = model or os.environ.get(cfg["model_env"]) or cfg["default_model"]
    from cua_kit import untrusted

    text, _ = untrusted.flag(pdf_text(pdf))  # a line in the PDF that talks to the model is marked as content
    schema = json.dumps(Invoice.model_json_schema(), indent=1)
    resp = client.chat.completions.create(
        model=model,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": EXTRACTION_PROMPT + "\nReply with one JSON object that matches this JSON Schema:\n" + schema},
            {"role": "user", "content": f"Invoice text (one value per line, as extracted from the PDF):\n\n{text}"},
        ],
    )
    raw = resp.choices[0].message.content or ""
    raw = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
    invoice = Invoice.model_validate_json(raw)
    invoice.source_file = pdf.name
    return invoice


# ----------------------------------------------------------------------------- offline extractor

_LABELS = {
    "invoice_number": ["Invoice No", "Bill No."],
    "invoice_date": ["Invoice Date", "Dated"],
    "po_number": ["PO Number", "Customer PO"],
    "tax_amount": ["IGST @", "GST 18%", "CGST+SGST"],
    "total": ["Total Amount Due", "Grand Total"],
}
_TAX_ID = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")


def _num(text: str) -> float:
    return float(text.replace(",", "").strip())


def _value_after(lines: list[str], label: str) -> str | None:
    for i, line in enumerate(lines):
        if line.startswith(label):
            rest = line[len(label):].split(":", 1)[-1].strip() if ":" in line else line[len(label):].strip()
            if rest and not rest.endswith("%:"):
                return rest
            if i + 1 < len(lines):
                return lines[i + 1].strip()
    return None


def _iso_date(text: str) -> str:
    for fmt in ("%d %b %Y", "%d-%b-%Y", "%d/%m/%Y", "%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(text.strip(), fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"unrecognised date {text!r}")


def pdf_text(pdf: Path) -> str:
    """One text run per line, in drawing order.

    `page.extract_text()` changed its layout in pypdf 7 (it joins runs on the same baseline into one line),
    which broke a parser written against pypdf 6. Collecting the runs with a visitor gives the same
    output on pypdf 4 through 7, so the offline parser and the model prompt see stable text."""
    from pypdf import PdfReader

    runs: list[str] = []
    for page in PdfReader(str(pdf)).pages:
        page.extract_text(visitor_text=lambda text, *_: runs.append(text))
    return "\n".join(r.strip() for r in runs if r.strip())


def extract_offline(pdf: Path) -> Invoice:
    text = pdf_text(pdf)
    lines = [l.strip() for l in text.splitlines() if l.strip()]

    def field(name: str) -> str | None:
        for label in _LABELS[name]:
            v = _value_after(lines, label)
            if v:
                return v
        return None

    vendor_name = lines[0].title() if lines[0].isupper() else lines[0]
    tax_ids = _TAX_ID.findall(text)
    # The first GSTIN printed belongs to the seller; the buyer's appears under "Bill to".
    vendor_tax_id = tax_ids[0] if tax_ids else ""

    # Line items: after the header row ending in Amount/Value, groups of (no, desc, qty, rate, amount).
    items: list[LineItem] = []
    try:
        start = next(i for i, l in enumerate(lines) if l in ("Amount", "Value")) + 1
    except StopIteration:
        start = len(lines)
    i = start
    while i + 4 < len(lines) and lines[i].isdigit():
        _, desc, qty, rate, amt = lines[i : i + 5]
        items.append(LineItem(description=desc, quantity=_num(qty), unit_price=_num(rate), amount=_num(amt)))
        i += 5

    currency = "INR"
    for l in lines:
        m = re.search(r"Currency:\s*([A-Z]{3})|\((INR|USD|EUR)\)", l)
        if m:
            currency = m.group(1) or m.group(2)
            break

    return Invoice(
        vendor_name=vendor_name,
        vendor_tax_id=vendor_tax_id,
        invoice_number=field("invoice_number") or "",
        invoice_date=_iso_date(field("invoice_date") or ""),
        po_number=field("po_number"),
        currency=currency,
        lines=items,
        tax_amount=_num(field("tax_amount") or "0"),
        total=_num(field("total") or "0"),
        source_file=pdf.name,
    )


# ----------------------------------------------------------------------------- validation


def match_vendor(invoice: Invoice) -> str | None:
    """Vendor master lookup by tax ID first (exact), then by normalised name."""
    for v in VENDORS:
        if v["tax_id"] == invoice.vendor_tax_id:
            return v["id"]
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())  # noqa: E731
    for v in VENDORS:
        if norm(v["name"]) == norm(invoice.vendor_name):
            return v["id"]
    return None


def validate(invoice: Invoice) -> Checked:
    issues = []
    vendor_id = match_vendor(invoice)
    if not vendor_id:
        issues.append(f"Vendor '{invoice.vendor_name}' ({invoice.vendor_tax_id or 'no tax ID'}) is not in the vendor master.")
    if not invoice.invoice_number:
        issues.append("Invoice number missing.")
    if not invoice.lines:
        issues.append("No line items found.")
    for n, line in enumerate(invoice.lines, 1):
        if abs(line.quantity * line.unit_price - line.amount) > 0.01:
            issues.append(f"Line {n}: {line.quantity:g} x {line.unit_price:,.2f} is not {line.amount:,.2f}.")
    subtotal = round(sum(l.amount for l in invoice.lines), 2)
    if abs(subtotal + invoice.tax_amount - invoice.total) > 0.01:
        issues.append(
            f"Lines ({subtotal:,.2f}) + tax ({invoice.tax_amount:,.2f}) = {subtotal + invoice.tax_amount:,.2f}, "
            f"but the invoice total says {invoice.total:,.2f}."
        )
    try:
        datetime.strptime(invoice.invoice_date, "%Y-%m-%d")
    except ValueError:
        issues.append(f"Invoice date {invoice.invoice_date!r} is not a valid date.")
    return Checked(invoice=invoice, vendor_id=vendor_id, issues=issues)


def portal_date(iso: str) -> str:
    return datetime.strptime(iso, "%Y-%m-%d").strftime("%d/%m/%Y")
