"""Streamlit UI: proof packaging artwork against the copy deck and the last approved version.

    streamlit run app.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from proof_agent.llm import pick_provider
from proof_agent.proof import APPROVE, load_json, proof_all
from proof_agent.report import write_reports
from proof_agent.vision import MockVision, default_live_vision

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
S = ROOT / "samples"
st.set_page_config(page_title="Artwork proofing", page_icon="🧾", layout="wide")
st.title("🧾 Packaging artwork proofing")
st.caption("Checks each proof against the approved copy deck, the labelling basics and every pixel that changed "
           "since the last approved artwork, before it goes to print.")

provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider in ("deepseek", "openrouter") else 0)
use_sample = st.sidebar.checkbox("Use the sample snack pack", value=True)
deck_up = prev_up = proofs_up = None
if not use_sample:
    deck_up = st.file_uploader("Copy deck JSON (same shape as samples/copy_deck.json)", type=["json"])
    prev_up = st.file_uploader("Last approved artwork", type=["png"])
    proofs_up = st.file_uploader("New proofs", type=["png"], accept_multiple_files=True)

if st.button("Proof", type="primary"):
    if mode.startswith("Mock") and not use_sample:
        st.error("Mock mode replays saved readings for the sample only. Switch to Live for your own artwork.")
        st.stop()
    deck_path, prev, proofs = S / "copy_deck.json", S / "artwork" / "v1_approved.png", \
        [S / "artwork" / f"proof_{k}.png" for k in "ABCD"]
    if not use_sample:
        if not (deck_up and prev_up and proofs_up):
            st.error("Upload the copy deck, the last approved artwork and at least one proof.")
            st.stop()
        tmp = Path(tempfile.mkdtemp())
        deck_path, prev = tmp / "deck.json", tmp / "previous.png"
        deck_path.write_bytes(deck_up.getbuffer())
        prev.write_bytes(prev_up.getbuffer())
        proofs = []
        for f in proofs_up:
            (tmp / f.name).write_bytes(f.getbuffer())
            proofs.append(tmp / f.name)
    deck = load_json(deck_path)
    vision = MockVision(S / "mock_readings.json") if mode.startswith("Mock") else default_live_vision()
    with st.spinner("Proofing…"):
        results = proof_all(proofs, prev, deck, load_json(ROOT / "rules" / "proof_rules.json"), vision)
        paths = write_reports(results, proofs[0].parent, deck, tempfile.mkdtemp())
    st.metric("Approved", f"{sum(r.decision == APPROVE for r in results)} of {len(results)}")
    for r in results:
        with st.container(border=True):
            left, right = st.columns([3, 2])
            left.image(str(paths[f"markup_{r.name}"]))
            right.markdown(f"**{r.name}** · `{r.decision}`")
            for i, f in enumerate(r.findings, 1):
                right.markdown(f"{i}. **{f.kind}** · {f.message}")
            if not r.findings:
                right.markdown("Matches the copy deck; only the approved areas changed.")
