"""Streamlit UI: upload a video ad, get a compliance verdict with timestamped issues.

    streamlit run app.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from ad_agent.llm import pick_provider
from ad_agent.report import write_report
from ad_agent.rules import check, load_rules
from ad_agent.video import probe
from ad_agent.vision import MockVision, default_live_vision

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
RULES = load_rules(ROOT / "rules" / "fund_ad_rules.json")
st.set_page_config(page_title="Video ad compliance", page_icon="🎞️", layout="wide")
st.title("🎞️ Video ad compliance")
st.caption("Checks a video ad against platform specs, the brand's end card and advertising rules before it goes live.")

provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider in ("deepseek", "openrouter") else 0)
channel = st.sidebar.selectbox("Channel", list(RULES["channels"]))
sample = st.sidebar.selectbox("Sample ad", ["ad_A.mp4 (breaks rules)", "ad_B.mp4 (compliant)", "Upload my own"])
upload = st.file_uploader("Video ad", type=["mp4", "mov"]) if sample == "Upload my own" else None

if st.button("Check ad", type="primary"):
    if mode.startswith("Mock") and upload:
        st.error("Mock mode only knows the sample ads. Switch to Live for your own video.")
        st.stop()
    tmp = Path(tempfile.mkdtemp())
    video = ROOT / "samples" / sample.split(" ")[0]
    if upload:
        video = tmp / upload.name
        video.write_bytes(upload.getbuffer())
    vision = MockVision(ROOT / "samples" / "mock_scenes.json") if mode.startswith("Mock") else default_live_vision()
    with st.spinner("Reading key frames…"):
        meta = probe(video)
        call = vision.read(meta, RULES["brand"])
        rep = check(meta, call.reading, RULES, channel)
        paths = write_report(video, rep, {"model": call.model, "input_tokens": call.input_tokens,
                                          "output_tokens": call.output_tokens, "cost_usd": call.cost_usd}, tmp / "out")
    (st.error if rep.verdict == "FIX_REQUIRED" else st.success)(f"{rep.verdict} · {len(rep.issues)} issue(s)")
    left, right = st.columns([1, 2])
    left.video(str(video))
    with right:
        for i in rep.issues:
            st.markdown(f"- **{i.rule}** {'' if i.at_s is None else f'at {i.at_s:.1f}s'}: {i.message}")
        if paths["sheet"].exists():
            st.image(str(paths["sheet"]))
