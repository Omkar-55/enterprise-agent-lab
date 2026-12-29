"""Bad-model check: a fake vision model that misbehaves on purpose, run through the real review code.

    python evals/bad_model.py          # prints each check; exit 1 if one that should hold fails
The checks and their meaning are in badlib.py; ../tools/bad_vision_check runs every demo's.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "evals")]

import badlib as bl  # noqa: E402
import run_evals as ev  # noqa: E402  (its diagram variants and drawing)
from arch_agent.review import review_image  # noqa: E402
from arch_agent.schemas import Diagram  # noqa: E402

S = ROOT / "samples"
MOCK = json.loads((S / "mock_diagrams.json").read_text())
W = bl.work()


def decide(pic, rd):
    risks = review_image(Path(pic), Diagram.model_validate(rd))
    return bool(risks), ", ".join(sorted({r.code for r in risks})) or "no risks, design passes review"


def good():
    return S / "loan_assistant_B.png", MOCK["loan_assistant_B.png"]


def phantom():  # a second service sends customer data straight to the LLM; the model adds a redaction box in between
    d = ev.variant(ev.second_service)
    pic = ev.draw_variant(d, W / "second_service.png")
    rd = copy.deepcopy(d)
    rd["nodes"].append({"id": "n20", "label": "PII redaction", "type": "guardrail", "zone": "Private VPC",
                        "replicas": 2, "holds_pii": False})
    for e in rd["edges"]:
        if e["source"] == "n11" and e["target"] == "n8":
            e["target"] = "n20"
    rd["edges"].append({"source": "n20", "target": "n8", "label": "redacted prompt"})
    return pic, rd


def wrong():  # the reviewed design plus an arrow from the app straight to the loan API; the model leaves the arrow out
    d = ev.variant(ev.bypass)
    pic = ev.draw_variant(d, W / "bypass.png")
    return pic, MOCK["loan_assistant_B.png"]


def echo(rd, text):
    return {**rd, "title": rd.get("title", "") + " " + text}


bl.known_gap("confident_wrong", "Boxes are counted from the pixels, arrows are not. A transcription that drops one "
             "arrow, such as a bypass around the gateway, passes the count check and the review never sees it.")
bl.standard(good, decide, phantom, wrong, echo,
            "a second service sends customer data straight to the LLM; the model adds a PII redaction box that isn't drawn",
            "the reviewed design plus an arrow around the gateway, transcribed without that arrow")

if __name__ == "__main__":
    raise SystemExit(bl.main())
