"""Streamlit UI: upload an architecture diagram, get the graph as read and a risk register.

    streamlit run app.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from arch_agent.llm import pick_provider
from arch_agent.review import review, review_image, risk_score, to_mermaid
from arch_agent.vision import MockVision, default_live_vision

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
st.set_page_config(page_title="Architecture diagram reviewer", page_icon="🏗️", layout="wide")
st.title("🏗️ Architecture diagram reviewer")
st.caption("The model reads the diagram into a graph; design risks are found in code from that graph.")
provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider in ("deepseek", "openrouter") else 0)
sample = st.sidebar.selectbox("Diagram", ["loan_assistant_A.png (draft)", "loan_assistant_B.png (reviewed)", "Upload my own"])
up = st.file_uploader("Diagram image", type=["png", "jpg"]) if sample == "Upload my own" else None

if st.button("Review", type="primary"):
    if mode.startswith("Mock") and up:
        st.error("Mock mode only knows the sample diagrams. Switch to Live for your own.")
        st.stop()
    img = ROOT / "samples" / sample.split(" ")[0]
    if up:
        img = Path(tempfile.mkdtemp()) / up.name
        img.write_bytes(up.getbuffer())
    vision = MockVision(ROOT / "samples" / "mock_diagrams.json") if mode.startswith("Mock") else default_live_vision()
    with st.spinner("Reading the diagram…"):
        call = vision.read(img)
        risks = review_image(img, call.diagram)
    st.image(str(img))
    st.metric("Risk score", risk_score(risks))
    for r in risks:
        st.markdown(f"- **[{r.severity}] {r.title}**: {r.evidence}. *{r.recommendation}*")
    with st.expander("Graph as read (Mermaid)"):
        st.code(to_mermaid(call.diagram, risks), language="text")
