"""Streamlit UI: a claims queue routed from photos.

    streamlit run app.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from claim_agent.llm import pick_provider
from claim_agent.triage import FAST, REVIEW, SIU, load_claims, load_rules, triage
from claim_agent.vision import MockVision, default_live_vision

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
st.set_page_config(page_title="Claim photo triage", page_icon="🚗", layout="wide")
st.title("🚗 Claim photo triage")
st.caption("Routes motor claims to fast-track, adjuster review or fraud investigation from the photos. "
           "It never denies a claim.")

provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider in ("deepseek", "openrouter") else 0)
use_sample = st.sidebar.checkbox("Use the 6 sample claims", value=True)
sheet = photos = None
if not use_sample:
    sheet = st.file_uploader("Claims CSV", type=["csv"])
    photos = st.file_uploader("Claim photos", type=["jpg", "jpeg", "png"], accept_multiple_files=True)

if st.button("Triage", type="primary"):
    if mode.startswith("Mock") and not use_sample:
        st.error("Mock mode replays saved assessments for the sample only. Switch to Live for your own claims.")
        st.stop()
    csv_path, photo_dir = ROOT / "samples" / "claims.csv", ROOT / "samples" / "photos"
    if not use_sample:
        if not sheet or not photos:
            st.error("Upload a claims CSV and its photos.")
            st.stop()
        tmp = Path(tempfile.mkdtemp())
        csv_path, photo_dir = tmp / "claims.csv", tmp / "photos"
        photo_dir.mkdir()
        csv_path.write_bytes(sheet.getbuffer())
        for f in photos:
            (photo_dir / f.name).write_bytes(f.getbuffer())
    vision = MockVision(ROOT / "samples" / "mock_assessments.json") if mode.startswith("Mock") else default_live_vision()
    with st.spinner("Checking photos…"):
        results = triage(load_claims(csv_path), photo_dir, vision, load_rules(ROOT / "rules" / "repair_costs.json"))
    m = st.columns(3)
    m[0].metric("Fast-track", sum(r.route == FAST for r in results))
    m[1].metric("Adjuster review", sum(r.route == REVIEW for r in results))
    m[2].metric("SIU referral", sum(r.route == SIU for r in results))
    for r in results:
        with st.container(border=True):
            left, right = st.columns([1, 2])
            left.image(str(photo_dir / r.claim.photos[0]))
            right.markdown(f"**{r.claim.claim_id}** · `{r.route}` · claimed INR {r.claim.claimed_amount:,.0f} · "
                           f"tariff INR {r.estimate:,.0f}")
            for x in r.reasons:
                right.markdown(f"- {x}")
