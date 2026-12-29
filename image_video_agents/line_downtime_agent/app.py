"""Streamlit UI: packing-line camera clips turned into a downtime report.

    streamlit run app.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from line_agent.analysis import check_clip, load_rules
from line_agent.llm import pick_provider
from line_agent.report import LABEL, write_reports
from line_agent.vision import MockVision, default_live_vision

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
S = ROOT / "samples"
st.set_page_config(page_title="Line downtime", page_icon="🏭", layout="wide")
st.title("🏭 Packing-line downtime from camera clips")
st.caption("Counts cartons at the photo-eye, finds every stop, decides its cause from pixels, and asks the model "
           "to read the HMI and fault code. Stops where the two disagree are marked for review.")

provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider in ("deepseek", "openrouter") else 0)
use_sample = st.sidebar.checkbox("Use the 3 sample clips", value=True)
rules = load_rules(ROOT / "rules" / "line_rules.json")
uploads = None
if not use_sample:
    st.info("Your camera must match the regions in rules/line_rules.json (photo-eye x, belt band, stack light).")
    uploads = st.file_uploader("Camera clips", type=["mp4", "mov"], accept_multiple_files=True)

if st.button("Analyse clips", type="primary"):
    if mode.startswith("Mock") and not use_sample:
        st.error("Mock mode replays saved readings for the sample only. Switch to Live for your own clips.")
        st.stop()
    clips = [S / "clips" / f"line3_cam_{c}.mp4" for c in "ABC"]
    if not use_sample:
        if not uploads:
            st.error("Upload at least one clip.")
            st.stop()
        tmp = Path(tempfile.mkdtemp())
        clips = []
        for f in uploads:
            (tmp / f.name).write_bytes(f.getbuffer())
            clips.append(tmp / f.name)
    vision = MockVision(S / "mock_readings.json") if mode.startswith("Mock") else default_live_vision()
    with st.spinner("Reading frames…"):
        work = tempfile.mkdtemp()
        results = [check_clip(c.stem, c, vision, rules, work) for c in clips]
        out = Path(tempfile.mkdtemp())
        paths = write_reports(results, out, rules)
    m = st.columns(4)
    m[0].metric("Units", sum(len(r.unit_times) for r in results))
    m[1].metric("Stops", sum(len(r.stops) for r in results))
    m[2].metric("Unplanned downtime", f"{sum(r.oee['downtime_s'] for r in results):.0f}s")
    m[3].metric("Need review", sum(s.status == "needs review" for r in results for s in r.stops))
    st.image(str(paths["timeline"]))
    for r in results:
        with st.container(border=True):
            st.markdown(f"**{r.clip}** · {len(r.unit_times)} units · OEE (A×P) {r.oee['oee_ap']:.0%}")
            for w in r.warnings:
                st.warning(w)
            for s in r.stops:
                st.markdown(f"- {s.start:.0f}-{s.end:.0f}s **{LABEL[s.cause]}** · {s.status}"
                            + (f" · {s.fault_code}" if s.fault_code else "") + (f" · {'; '.join(s.notes)}" if s.notes else ""))
            if f"{r.clip}_stops" in paths:
                st.image(str(paths[f"{r.clip}_stops"]))
    st.download_button("Download report.md", (out / "report.md").read_text(), "report.md")
