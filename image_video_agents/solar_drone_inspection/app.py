"""Streamlit UI: thermal drone flights over a solar block turned into a fault list.

    streamlit run app.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from pv_agent.inspect import inspect_flight, load_rules
from pv_agent.llm import pick_provider
from pv_agent.report import LABEL, write_reports
from pv_agent.vision import MockVision, default_live_vision

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
S = ROOT / "samples"
st.set_page_config(page_title="Solar thermal inspection", page_icon="☀️", layout="wide")
st.title("☀️ Solar farm thermal inspection from drone video")
st.caption("Stitches the flight into one temperature map, finds each panel, flags hot cells, failed bypass diodes "
           "and offline panels or strings, and checks the flight was flown in enough sun to count.")

provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider in ("deepseek", "openrouter") else 0)
use_sample = st.sidebar.checkbox("Use the 3 sample flights", value=True)
rules = load_rules(ROOT / "rules" / "inspection_rules.json")
uploads = None
if not use_sample:
    st.info("Flights must use an ironbow palette with the scale range set in rules/inspection_rules.json.")
    uploads = st.file_uploader("Thermal flight videos", type=["mp4", "mov"], accept_multiple_files=True)

if st.button("Inspect flights", type="primary"):
    if mode.startswith("Mock") and not use_sample:
        st.error("Mock mode replays saved readings for the sample only. Switch to Live for your own flights.")
        st.stop()
    flights = [S / "flights" / f"flight_0{i}.mp4" for i in (1, 2, 3)]
    if not use_sample:
        if not uploads:
            st.error("Upload at least one flight.")
            st.stop()
        tmp = Path(tempfile.mkdtemp())
        flights = []
        for f in uploads:
            (tmp / f.name).write_bytes(f.getbuffer())
            flights.append(tmp / f.name)
    vision = MockVision(S / "mock_readings.json") if mode.startswith("Mock") else default_live_vision()
    with st.spinner("Stitching and checking…"):
        work = tempfile.mkdtemp()
        results = [inspect_flight(f.stem, f, vision, rules, work) for f in flights]
        out = Path(tempfile.mkdtemp())
        paths = write_reports(results, out, rules)
    m = st.columns(4)
    m[0].metric("Panels checked", sum(len(r.panels) for r in results))
    m[1].metric("Urgent", sum(a.severity == "urgent" for r in results for a in r.anomalies))
    m[2].metric("Findings", sum(len(r.anomalies) for r in results))
    m[3].metric("Need review", sum(a.status == "needs review" for r in results for a in r.anomalies))
    for r in results:
        with st.container(border=True):
            st.markdown(f"**{r.flight}** · {len(r.panels)} panels · {'valid' if r.valid else 'provisional'}")
            for w in r.warnings:
                st.warning(w)
            for a in r.anomalies:
                st.markdown(f"- **{', '.join(a.members or [a.pid])}** {LABEL[a.kind]} +{a.delta_c:.0f}°C · {a.severity} · {a.status}")
            st.image(str(paths[f"{r.flight}_map"]))
    st.download_button("Download work_orders.csv", (out / "work_orders.csv").read_text(), "work_orders.csv")
