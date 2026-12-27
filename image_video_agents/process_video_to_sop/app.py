"""Streamlit UI: upload a recording, get a reviewed SOP.

    streamlit run app.py
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import streamlit as st

from sop_agent.analyzers import MockAnalyzer, default_live_analyzer
from sop_agent.pipeline import run

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
SAMPLE = ROOT / "samples" / "invoice_approval.mp4"

st.set_page_config(page_title="Process video to SOP", page_icon="🎬", layout="wide")
st.title("🎬 Process video → SOP")
st.caption("Record a task once. Get a step-by-step SOP with screenshots, PII blurred, and a quality score.")

from sop_agent.llm import PROVIDERS, pick_provider  # noqa: E402

provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider else 0)
default_model = PROVIDERS[provider]["default_model"] if provider in PROVIDERS else os.getenv("SOP_MODEL", "gemini-3.5-flash")
st.sidebar.caption(f"Provider: {provider or 'none (add a key to .env)'}")
model = st.sidebar.text_input("Model", default_model, disabled=mode.startswith("Mock"))
use_sample = st.sidebar.checkbox("Use the sample invoice approval recording", value=True)
upload = None if use_sample else st.file_uploader("Screen recording", type=["mp4", "mov", "webm"])

if use_sample:
    st.video(str(SAMPLE))

if st.button("Generate SOP", type="primary"):
    if mode.startswith("Mock") and not use_sample:
        st.error("Mock mode replays a saved response, so it only works with the sample. Switch to Live for your own video.")
        st.stop()
    tmp = Path(tempfile.mkdtemp())
    video = SAMPLE
    if upload:
        video = tmp / upload.name
        video.write_bytes(upload.getbuffer())
    analyzer = MockAnalyzer() if mode.startswith("Mock") else default_live_analyzer(model=model)
    golden = ROOT / "samples" / "invoice_approval.golden.json" if use_sample else None
    with st.spinner("Watching the recording…"):
        r = run(video, tmp / "out", analyzer, golden=golden)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Steps", len(r.analysis.draft.steps))
    c2.metric("Quality", f"{r.report.score}/100")
    c3.metric("Status", "Needs review" if r.report.needs_review else "Ready")
    cost = r.run_info["cost_usd"]
    c4.metric("Est. cost", f"${cost:.4f}" if cost is not None else "n/a")
    if r.eval:
        st.info(f"Against the hand-written golden SOP: recall {r.eval['step_recall']}, precision "
                f"{r.eval['step_precision']}, PII blurred {r.eval['pii_redaction_recall']}")
    left, right = st.columns([3, 2])
    with left:
        d = r.analysis.draft
        st.subheader(d.title)
        st.write(d.process_summary)
        for n, s in enumerate(d.steps, 1):
            st.markdown(f"**{n}. {s.action}** `{s.timestamp}`" + (" 🔒" if s.sensitive_data else ""))
            if s.expected_result:
                st.caption(f"You should see: {s.expected_result}")
            if n in r.screenshots:
                st.image(str(r.screenshots[n]))
        if d.open_questions:
            st.markdown("**Open questions for the process owner**")
            for q in d.open_questions:
                st.markdown(f"- {q}")
    with right:
        st.subheader("Quality checks")
        for f in r.report.findings:
            (st.error if f.severity == "block" else st.warning if f.severity == "warn" else st.caption)(
                f"{f.code} {('· step ' + str(f.step)) if f.step else ''}: {f.message}")
        st.download_button("Download SOP (HTML)", r.sop_html.read_bytes(), "SOP.html", "text/html")
        st.download_button("Download SOP (JSON)", (r.out_dir / "sop.json").read_bytes(), "sop.json")
