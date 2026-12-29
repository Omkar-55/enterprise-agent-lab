"""Streamlit UI: make a webinar recording safe to publish.

    streamlit run app.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from webinar_agent.llm import pick_provider
from webinar_agent.publish import check_recording, load_rules
from webinar_agent.report import ts, write_reports
from webinar_agent.vision import MockVision, default_live_vision

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
S = ROOT / "samples"
st.set_page_config(page_title="Webinar publish check", page_icon="🎬", layout="wide")
st.title("🎬 Webinar publish check")
st.caption("Finds every slide and pop-up in a recording, cuts slides marked internal or confidential and any "
           "notification over the shared screen, crops out the attendee chat, and writes chapters on the edited timeline.")

provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider in ("deepseek", "openrouter") else 0)
use_sample = st.sidebar.checkbox("Use the 2 sample recordings", value=True)
render_video = st.sidebar.checkbox("Write the edited video", value=False)
rules = load_rules(ROOT / "rules" / "publish_rules.json")
uploads = None
if not use_sample:
    st.info("Your platform's layout must match the screen and pop-up regions in rules/publish_rules.json.")
    uploads = st.file_uploader("Recordings", type=["mp4", "mov"], accept_multiple_files=True)

if st.button("Check recordings", type="primary"):
    if mode.startswith("Mock") and not use_sample:
        st.error("Mock mode replays saved readings for the samples only. Switch to Live for your own recordings.")
        st.stop()
    videos = {f"webinar_0{i}": S / "webinars" / f"webinar_0{i}.mp4" for i in (1, 2)}
    if not use_sample:
        if not uploads:
            st.error("Upload at least one recording.")
            st.stop()
        tmp = Path(tempfile.mkdtemp())
        videos = {}
        for f in uploads:
            (tmp / f.name).write_bytes(f.getbuffer())
            videos[Path(f.name).stem] = tmp / f.name
    vision = MockVision(S / "mock_readings.json") if mode.startswith("Mock") else default_live_vision()
    with st.spinner("Scanning…"):
        work = tempfile.mkdtemp()
        results = [check_recording(k, v, vision, rules, work) for k, v in videos.items()]
        out = Path(tempfile.mkdtemp())
        paths = write_reports(results, videos, out, rules, render_video=render_video)
    for r in results:
        with st.container(border=True):
            st.markdown(f"**{r.recording}** · `{r.verdict}` · {len(r.slides)} slides · {len(r.cuts)} cut(s)")
            for c in r.cuts:
                st.markdown(f"- {ts(c.start)}-{ts(c.end)} {c.reason} · {c.status}")
            st.code("\n".join(f"{ts(t)} {c}" for t, c in r.chapters), language=None)
            st.image(str(paths[f"{r.recording}_sheet"]))
            if render_video:
                st.video(str(paths[f"{r.recording}_published"]))
