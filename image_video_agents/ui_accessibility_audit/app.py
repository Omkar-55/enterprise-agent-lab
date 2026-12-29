"""Streamlit UI: drop in app screenshots, get WCAG issues with fixes.

    streamlit run app.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from a11y_agent.audit import audit
from a11y_agent.llm import pick_provider
from a11y_agent.report import annotate
from a11y_agent.vision import MockVision, default_live_vision

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
st.set_page_config(page_title="UI accessibility audit", page_icon="♿", layout="wide")
st.title("♿ UI accessibility audit")
st.caption("Contrast and tap sizes measured from pixels; labels and colour-only states from the model. WCAG 2.2.")
provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider in ("deepseek", "openrouter") else 0)
scale = st.sidebar.selectbox("Pixels per point", [2.0, 3.0, 1.0])
sample = st.sidebar.selectbox("Screen", ["signin_A.png (before)", "signin_B.png (after)", "Upload my own"])
up = st.file_uploader("Screenshot", type=["png", "jpg"]) if sample == "Upload my own" else None

if st.button("Audit", type="primary"):
    if mode.startswith("Mock") and up:
        st.error("Mock mode only knows the sample screens. Switch to Live for your own screenshot.")
        st.stop()
    tmp = Path(tempfile.mkdtemp())
    shot = ROOT / "samples" / sample.split(" ")[0]
    if up:
        shot = tmp / up.name
        shot.write_bytes(up.getbuffer())
    vision = MockVision(ROOT / "samples" / "mock_elements.json") if mode.startswith("Mock") else default_live_vision()
    with st.spinner("Reading the screen…"):
        call = vision.read(shot)
        res = audit(shot, call.reading, scale=scale)
        png = annotate(res, call.reading, tmp / "annotated.png")
    left, right = st.columns([1, 2])
    left.image(str(png))
    with right:
        st.metric("WCAG failures", res.fails)
        for i in res.issues:
            st.markdown(f"- **#{i.element_id} {i.wcag}** ({i.severity}): {i.message}" + (f". Fix: {i.fix}" if i.fix else ""))
