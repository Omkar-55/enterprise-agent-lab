"""LedgerLine AP 7: a deliberately old-fashioned accounts payable portal with no API.

It behaves like the systems back-office teams still key data into by hand:
server-rendered forms, dd/mm/yyyy dates, a vendor drop-down with codes, line items you add one row
at a time, a separate review page, and server-side checks (arithmetic, duplicates, date format).
Run it on its own to click around:  python -m invoice_entry_agent.portal
"""

from __future__ import annotations

import itertools
import re
import secrets
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from . import data

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
DATE_RX = re.compile(r"^\d{2}/\d{2}/\d{4}$")


def create_app() -> FastAPI:
    app = FastAPI(title="LedgerLine AP 7 (mock)", docs_url=None, redoc_url=None, openapi_url=None)
    state = {
        "sessions": set(),
        "drafts": {},
        "posted": [dict(p) for p in data.POSTED],
        "doc_seq": itertools.count(118),
        "draft_seq": itertools.count(1),
    }
    app.state.store = state

    def authed(request: Request) -> bool:
        return request.cookies.get("ll_session") in state["sessions"]

    def render(request: Request, name: str, **ctx) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(request, name, {"vendors": data.VENDORS, **ctx})

    def login_redirect() -> RedirectResponse:
        return RedirectResponse("/login", status_code=303)

    @app.get("/healthz", response_class=PlainTextResponse)
    def healthz() -> str:
        return "ok"

    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request):
        return render(request, "login.html", error=None)

    @app.post("/login")
    def login(request: Request, username: str = Form(""), password: str = Form("")):
        if data.USERS.get(username) != password:
            return render(request, "login.html", error="Invalid user ID or password.")
        token = secrets.token_hex(16)
        state["sessions"].add(token)
        resp = RedirectResponse("/home", status_code=303)
        resp.set_cookie("ll_session", token, httponly=True)
        return resp

    @app.get("/", response_class=HTMLResponse)
    @app.get("/home", response_class=HTMLResponse)
    def home(request: Request):
        if not authed(request):
            return login_redirect()
        return render(request, "home.html", posted=state["posted"])

    @app.get("/vendors", response_class=HTMLResponse)
    def vendors(request: Request):
        if not authed(request):
            return login_redirect()
        return render(request, "vendors.html")

    @app.get("/invoices", response_class=HTMLResponse)
    def register(request: Request):
        if not authed(request):
            return login_redirect()
        return render(request, "register.html", posted=state["posted"])

    @app.get("/invoices/new", response_class=HTMLResponse)
    def new_invoice(request: Request):
        if not authed(request):
            return login_redirect()
        return render(request, "invoice_form.html", form={}, lines=[{}, {}, {}], errors=[])

    @app.post("/invoices/new", response_class=HTMLResponse)
    async def submit_draft(request: Request):
        if not authed(request):
            return login_redirect()
        form = dict(await request.form())
        lines = _parse_lines(form)
        errors = _validate(form, lines, state["posted"])
        if errors:
            padded = lines + [{}] * max(0, 3 - len(lines))
            return render(request, "invoice_form.html", form=form, lines=padded, errors=errors)
        draft_id = f"D{next(state['draft_seq']):05d}"
        vendor = next(v for v in data.VENDORS if v["id"] == form["vendor_id"])
        state["drafts"][draft_id] = {
            "vendor_id": vendor["id"],
            "vendor_name": vendor["name"],
            "invoice_number": form["invoice_number"].strip(),
            "invoice_date": form["invoice_date"].strip(),
            "po_number": form.get("po_number", "").strip(),
            "currency": form.get("currency", "INR"),
            "lines": lines,
            "subtotal": round(sum(l["amount"] for l in lines), 2),
            "tax_amount": _num(form.get("tax_amount")),
            "total": _num(form.get("invoice_total")),
        }
        return RedirectResponse(f"/invoices/review/{draft_id}", status_code=303)

    @app.get("/invoices/review/{draft_id}", response_class=HTMLResponse)
    def review(request: Request, draft_id: str):
        if not authed(request):
            return login_redirect()
        draft = state["drafts"].get(draft_id)
        if not draft:
            return HTMLResponse("Draft not found", status_code=404)
        return render(request, "review.html", draft=draft, draft_id=draft_id)

    @app.post("/invoices/submit/{draft_id}")
    def post_invoice(request: Request, draft_id: str):
        if not authed(request):
            return login_redirect()
        draft = state["drafts"].pop(draft_id, None)
        if not draft:
            return HTMLResponse("Draft not found or already submitted", status_code=404)
        doc_no = f"AP-26-{next(state['doc_seq']):06d}"
        state["posted"].append({"doc_no": doc_no, **{k: draft[k] for k in ("vendor_id", "invoice_number", "invoice_date", "currency", "total")}})
        return RedirectResponse(f"/invoices/posted/{doc_no}", status_code=303)

    @app.get("/invoices/posted/{doc_no}", response_class=HTMLResponse)
    def posted(request: Request, doc_no: str):
        if not authed(request):
            return login_redirect()
        entry = next((p for p in state["posted"] if p["doc_no"] == doc_no), None)
        return render(request, "posted.html", entry=entry)

    return app


def _num(value) -> float:
    try:
        return round(float(str(value).replace(",", "").strip() or 0), 2)
    except ValueError:
        return float("nan")


def _parse_lines(form: dict) -> list[dict]:
    lines = []
    for i in range(1, 21):
        desc = str(form.get(f"line_{i}_desc", "")).strip()
        qty, price = form.get(f"line_{i}_qty", ""), form.get(f"line_{i}_price", "")
        if not desc and not str(qty).strip() and not str(price).strip():
            continue
        q, p = _num(qty), _num(price)
        lines.append({"desc": desc, "qty": q, "price": p, "amount": round(q * p, 2)})
    return lines


def _validate(form: dict, lines: list[dict], posted: list[dict]) -> list[str]:
    errors = []
    vendor_id = form.get("vendor_id", "")
    if not any(v["id"] == vendor_id for v in data.VENDORS):
        errors.append("E101 Select a vendor from the vendor master.")
    inv_no = str(form.get("invoice_number", "")).strip()
    if not inv_no:
        errors.append("E102 Invoice number is required.")
    inv_date = str(form.get("invoice_date", "")).strip()
    if not DATE_RX.match(inv_date):
        errors.append("E103 Invoice date must be in DD/MM/YYYY format.")
    else:
        try:
            datetime.strptime(inv_date, "%d/%m/%Y")
        except ValueError:
            errors.append("E103 Invoice date is not a valid calendar date.")
    if not lines:
        errors.append("E104 Enter at least one line item.")
    if any(not l["desc"] or l["qty"] != l["qty"] or l["price"] != l["price"] or l["qty"] <= 0 for l in lines):
        errors.append("E105 Every line needs a description, a quantity above zero and a unit price.")
    subtotal = round(sum(l["amount"] for l in lines), 2)
    tax, total = _num(form.get("tax_amount")), _num(form.get("invoice_total"))
    if total != total or abs(subtotal + tax - total) > 0.01:
        errors.append(f"E106 Lines ({subtotal:,.2f}) plus tax ({tax:,.2f}) do not equal the invoice total ({total:,.2f}).")
    dup = next((p for p in posted if p["vendor_id"] == vendor_id and p["invoice_number"].lower() == inv_no.lower()), None)
    if dup:
        errors.append(f"E201 Duplicate invoice: {inv_no} for this vendor is already posted as {dup['doc_no']}.")
    return errors


app = create_app()
