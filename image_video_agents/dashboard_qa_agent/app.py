"""Streamlit UI: QA dashboard screenshots against source data before the weekly send.

    streamlit run app.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from dash_agent.llm import pick_provider
from dash_agent.qa import BLOCK, FIX, SEND, load_dashboards, load_rules, qa_batch
from dash_agent.report import SHORT
from dash_agent.vision import MockVision, default_live_vision

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
S = ROOT / "samples"
st.set_page_config(page_title="Dashboard QA", page_icon="📊", layout="wide")
st.title("📊 Dashboard screenshot QA")
st.caption("Reads each dashboard screenshot, compares every number with the source data and measures the bars "
           "from the pixels, before the report goes to leadership.")

provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider in ("deepseek", "openrouter") else 0)
use_sample = st.sidebar.checkbox("Use the 6 sample dashboards", value=True)
shots = None
if not use_sample:
    st.info("Live mode checks your screenshots against the sample source data for 15-21 Dec 2026. "
            "For your own data, use the CLI with your own dashboards.csv and source files.")
    shots = st.file_uploader("Dashboard screenshots", type=["png", "jpg", "jpeg"], accept_multiple_files=True)

if st.button("Run QA", type="primary"):
    if mode.startswith("Mock") and not use_sample:
        st.error("Mock mode replays saved readings for the sample only. Switch to Live for your own screenshots.")
        st.stop()
    dashes, screens = load_dashboards(S / "dashboards.csv"), S / "screens"
    if not use_sample:
        if not shots:
            st.error("Upload at least one screenshot.")
            st.stop()
        screens = Path(tempfile.mkdtemp())
        base = dashes[0]
        dashes = []
        for i, f in enumerate(shots):
            (screens / f.name).write_bytes(f.getbuffer())
            dashes.append(type(base)(f"UPL-{i + 1:02d}", f.name, base.expected_period, base.source, base.previous_source))
    vision = MockVision(S / "mock_readings.json") if mode.startswith("Mock") else default_live_vision()
    with st.spinner("Checking…"):
        results = qa_batch(dashes, screens, S, vision, load_rules(ROOT / "rules" / "qa_rules.json"))
    m = st.columns(3)
    m[0].metric("Send", sum(r.route == SEND for r in results))
    m[1].metric("Fix first", sum(r.route == FIX for r in results))
    m[2].metric("Blocked", sum(r.route == BLOCK for r in results))
    for r in sorted(results, key=lambda r: [BLOCK, FIX, SEND].index(r.route)):
        with st.container(border=True):
            left, right = st.columns([3, 2])
            left.image(str(screens / r.dash.image))
            right.markdown(f"**{r.dash.dashboard_id}** · `{r.route}`")
            for f in r.findings or []:
                right.markdown(f"- **{SHORT.get(f.code, f.code)}:** {f.message}")
            if not r.findings:
                right.markdown("- Matches the source data")
