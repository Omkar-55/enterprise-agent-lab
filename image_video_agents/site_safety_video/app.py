"""Streamlit UI: warehouse camera clips checked for PPE and forklift-lane safety.

    streamlit run app.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from ppe_agent.llm import pick_provider
from ppe_agent.report import LABEL, write_reports
from ppe_agent.safety import CLEAR, COACHING, INCIDENT, check_clip, load_rules
from ppe_agent.vision import MockVision, default_live_vision

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
S = ROOT / "samples"
st.set_page_config(page_title="Site safety check", page_icon="🦺", layout="wide")
st.title("🦺 Site safety check from camera clips")
st.caption("Samples each clip once a second, checks hi-vis, hard hats and the forklift lane by zone, and logs "
           "incidents with every head pixelated. Nobody is identified.")

provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider in ("deepseek", "openrouter") else 0)
use_sample = st.sidebar.checkbox("Use the 3 sample camera clips", value=True)
rules = load_rules(ROOT / "rules" / "site_rules.json")
uploads = None
if not use_sample:
    st.info("Name each clip after a camera in rules/site_rules.json (for example dock_cam_A.mp4), so its zones apply.")
    uploads = st.file_uploader("Camera clips", type=["mp4", "mov"], accept_multiple_files=True)

if st.button("Check clips", type="primary"):
    if mode.startswith("Mock") and not use_sample:
        st.error("Mock mode replays saved readings for the sample only. Switch to Live for your own clips.")
        st.stop()
    clips = [S / "clips" / f"{c}.mp4" for c in ("dock_cam_A", "dock_cam_B", "dock_cam_C")]
    if not use_sample:
        if not uploads:
            st.error("Upload at least one clip.")
            st.stop()
        tmp = Path(tempfile.mkdtemp())
        clips = []
        for f in uploads:
            (tmp / f.name).write_bytes(f.getbuffer())
            clips.append(tmp / f.name)
        unknown = [c.stem for c in clips if c.stem not in rules["cameras"]]
        if unknown:
            st.error(f"No zones configured for: {', '.join(unknown)}")
            st.stop()
    vision = MockVision(S / "mock_readings.json") if mode.startswith("Mock") else default_live_vision()
    with st.spinner("Checking frames…"):
        work = tempfile.mkdtemp()
        results = [check_clip(c.stem, c, vision, rules, work) for c in clips]
        out = Path(tempfile.mkdtemp())
        write_reports(results, out)
    m = st.columns(3)
    m[0].metric("Incident", sum(r.verdict == INCIDENT for r in results))
    m[1].metric("Coaching", sum(r.verdict == COACHING for r in results))
    m[2].metric("Clear", sum(r.verdict == CLEAR for r in results))
    for r in results:
        with st.container(border=True):
            st.markdown(f"**{r.clip}** · `{r.verdict}` · {len(r.frames)} frames checked")
            snaps = sorted((out / "snapshots").glob(f"{r.clip}_*.png"))
            cols = st.columns(max(1, len(snaps)))
            for col, inc, snap in zip(cols, r.incidents, snaps):
                col.image(str(snap))
                col.caption(f"{LABEL.get(inc.code, inc.code)} · {inc.severity} · {inc.start_s:.0f}-{inc.end_s:.0f}s")
            for n in r.notes:
                st.caption(n)
