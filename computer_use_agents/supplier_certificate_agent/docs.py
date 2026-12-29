"""Read the certificates folder and decide, per portal row, what to do: replace, hold, chase or leave.

Everything here is plain code: the agent reads the portals, this decides, and a person approves each submission.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

HERE = Path(__file__).parent


@dataclass
class LocalDoc:
    file: str
    path: str
    organisation: str
    reference: str
    issuer: str
    valid_from: str
    valid_until: str
    sha256: str
    kind: str = ""          # register key, e.g. iso9001


@dataclass
class Row:
    """One document slot on a customer portal, as the agent read it."""

    portal: str
    doc_id: str
    title: str
    reference: str
    expires: str            # as the portal shows it
    status: str = ""


@dataclass
class Action:
    portal: str
    doc_id: str
    title: str
    kind: str
    decision: str           # replace | hold | chase | leave
    why: str
    file: str = ""
    values: dict = field(default_factory=dict)   # what to type, in the portal's own formats
    owner: str = ""


def load_register(path: Path = HERE / "register.yaml") -> dict:
    return yaml.safe_load(path.read_text())


def pdf_text(pdf: Path) -> str:
    """Text runs in drawing order (stable across pypdf 4 to 7)."""
    from pypdf import PdfReader

    runs: list[str] = []
    for page in PdfReader(str(pdf)).pages:
        page.extract_text(visitor_text=lambda text, *_: runs.append(text))
    return "\n".join(r.strip() for r in runs if r.strip())


_FIELDS = {"organisation": r"(?:Organisation|Insured):\s*(.+)", "reference": r"(?:Certificate number|Policy number|Declaration reference):\s*(\S+)",
           "issuer": r"(?:Issued by|Insurer):\s*(.+)", "valid_from": r"Valid from:\s*(\d{4}-\d{2}-\d{2})",
           "valid_until": r"Valid until:\s*(\d{4}-\d{2}-\d{2})"}


def read_folder(folder: Path, register: dict) -> list[LocalDoc]:
    docs = []
    for pdf in sorted(folder.glob("*.pdf")):
        text = pdf_text(pdf)
        got = {k: (m.group(1).strip() if (m := re.search(p, text)) else "") for k, p in _FIELDS.items()}
        kind = next((k for k, d in register["documents"].items() if re.search(d["match"], text, re.I)), "")
        docs.append(LocalDoc(file=pdf.name, path=str(pdf), sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(), kind=kind, **got))
    return docs


def parse_date(text: str) -> date | None:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d %b %Y"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


def kind_of(title: str, register: dict) -> str:
    return next((k for k, d in register["documents"].items() if re.search(d["match"], title, re.I)), "")


def decide(rows: list[Row], docs: list[LocalDoc], register: dict, today: date) -> list[Action]:
    window = today + timedelta(days=int(register["renew_within_days"]))
    supplier = register["supplier"]
    out = []
    for r in rows:
        kind = kind_of(r.title, register)
        owner = register["documents"].get(kind, {}).get("owner", "")
        a = Action(portal=r.portal, doc_id=r.doc_id, title=r.title, kind=kind, decision="leave", why="", owner=owner)
        expires = parse_date(r.expires)
        candidates = sorted((d for d in docs if d.kind == kind), key=lambda d: d.valid_until, reverse=True)
        best = candidates[0] if candidates else None
        if not kind:
            a.why = "not in our register; left for a person to look at"
        elif expires is None:
            a.decision, a.why = "hold", f"couldn't read the portal's expiry date ({r.expires!r})"
        elif expires > window:
            a.why = f"valid until {expires.isoformat()}, outside the {register['renew_within_days']}-day window"
        elif best is None:
            a.decision, a.why = "chase", f"expires {expires.isoformat()} and there is no renewed file in the folder"
        elif best.organisation != supplier:
            a.decision, a.why, a.file = "hold", f"the renewed file is for {best.organisation}, not {supplier}", best.file
        elif not best.valid_until or parse_date(best.valid_until) <= expires:
            a.decision, a.why, a.file = "chase", f"the file in the folder ({best.reference}) is not newer than the portal copy", best.file
        elif parse_date(best.valid_until) < today:
            a.decision, a.why, a.file = "hold", f"the file in the folder expired on {best.valid_until}", best.file
        else:
            fmt = register["customers"][r.portal]["date_format"]
            until = parse_date(best.valid_until)
            a.decision, a.file = "replace", best.file
            a.why = f"portal copy {'expired' if expires < today else 'expires'} {expires.isoformat()}; renewal {best.reference} runs to {best.valid_until}"
            a.values = {"reference": best.reference, "issuer": best.issuer, "valid_until": until.strftime(fmt),
                        "valid_until_iso": until.isoformat(), "sha256": best.sha256}
        out.append(a)
    return out


def reminder(a: Action, register: dict, customer: str) -> str:
    """A draft for the document's owner inside our company. Nothing is sent."""
    doc = register["documents"].get(a.kind, {}).get("title", a.title)
    if a.decision == "chase":
        ask = f"Could you send me the renewed {doc}? The {customer} portal shows ours {a.why.split(' and ')[0]}."
    else:
        ask = f"I held back the {doc} for {customer}: {a.why}. Could you check which file should go to them?"
    return f"To: {a.owner}\nSubject: {doc} for {customer}\n\nHi,\n\n{ask}\n\nThanks\n"


def as_dicts(items) -> list[dict]:
    return [asdict(i) for i in items]
