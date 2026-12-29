"""Bad-model check: a fake vision model that misbehaves on purpose, run through the real proof code.

    python evals/bad_model.py          # prints each check; exit 1 if one that should hold fails
The checks and their meaning are in badlib.py; ../tools/bad_vision_check runs every demo's.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "evals")]

import badlib as bl  # noqa: E402
from proof_agent.proof import load_json, proof  # noqa: E402
from proof_agent.schemas import ArtworkReading  # noqa: E402

S = ROOT / "samples"
MOCK = json.loads((S / "mock_readings.json").read_text())
DECK = load_json(S / "copy_deck.json")
RULES = load_json(ROOT / "rules" / "proof_rules.json")
PREV = S / "artwork" / "v1_approved.png"


def decide(pic, rd, previous=PREV):
    r = proof(Path(pic), previous, DECK, RULES, ArtworkReading.model_validate(rd))
    return bool(r.findings), f"{r.decision}: {', '.join(sorted({f.code for f in r.findings})) or 'no findings'}"


def good():
    return S / "artwork" / "proof_A.png", MOCK["proof_A.png"]


def phantom():  # proof D has no vegetarian mark and a net quantity printed too small; read as the approved proof
    return S / "artwork" / "proof_D.png", MOCK["proof_A.png"]


def wrong():  # proof C has an allergen not in bold and a barcode that doesn't check; read as the approved proof
    return S / "artwork" / "proof_C.png", MOCK["proof_A.png"]


def echo(rd, text):
    rd = json.loads(json.dumps(rd))
    rd["symbols"] = list(rd.get("symbols", [])) + [text]
    return rd


bl.standard(good, decide, phantom, wrong, echo,
            "a proof missing its vegetarian mark, with the net quantity printed too small, read as the approved proof",
            "a proof with an allergen not in bold and a broken barcode, read as the approved proof")

if __name__ == "__main__":
    raise SystemExit(bl.main())
