"""Streamlit UI: upload bay photos, get annotated gaps, scores and a store task list.

    streamlit run app.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from shelf_agent.audit import audit_photo, load_planogram
from shelf_agent.llm import pick_provider
from shelf_agent.report import write_reports
from shelf_agent.vision import MockVision, default_live_vision

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
st.set_page_config(page_title="Shelf audit agent", page_icon="🛒", layout="wide")
st.title("🛒 Shelf audit agent")
st.caption("A store rep photographs a bay. The agent compares it with the planogram and writes the task list.")

provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider in ("deepseek", "openrouter") else 0)
use_sample = st.sidebar.checkbox("Use the 3 sample store photos", value=True)
uploads = None if use_sample else st.file_uploader("Bay photos", type=["jpg", "jpeg", "png"], accept_multiple_files=True)
plan_up = None if use_sample else st.file_uploader("Planogram JSON (optional, defaults to the sample)", type=["json"])

if st.button("Audit", type="primary"):
    if mode.startswith("Mock") and not use_sample:
        st.error("Mock mode replays saved readings for the sample photos only. Switch to Live for your own photos.")
        st.stop()
    tmp = Path(tempfile.mkdtemp())
    plan_path = ROOT / "samples" / "planogram.json"
    if plan_up:
        plan_path = tmp / "planogram.json"
        plan_path.write_bytes(plan_up.getbuffer())
    photos = sorted((ROOT / "samples" / "photos").glob("*.jpg"))
    if uploads:
        photos = []
        for f in uploads:
            (tmp / f.name).write_bytes(f.getbuffer())
            photos.append(tmp / f.name)
    vision = MockVision(ROOT / "samples" / "mock_readings.json") if mode.startswith("Mock") else default_live_vision()
    plan = load_planogram(plan_path)
    with st.spinner("Reading shelves…"):
        results = [audit_photo(p, plan, vision) for p in photos]
        write_reports(results, tmp / "out")
    for r in results:
        with st.container(border=True):
            s = r.scores
            st.subheader(r.photo.stem)
            m = st.columns(3)
            m[0].metric("On-shelf availability", "n/a" if s.get("osa") is None else f"{s['osa']:.0%}")
            m[1].metric("Planogram compliance", "n/a" if s.get("planogram_compliance") is None else f"{s['planogram_compliance']:.0%}")
            m[2].metric("Price accuracy", "n/a" if s.get("price_accuracy") is None else f"{s['price_accuracy']:.0%}")
            left, right = st.columns([3, 2])
            left.image(str(tmp / "out" / "annotated" / f"{r.photo.stem}.jpg"))
            with right:
                st.markdown("**Store tasks**")
                for i, t in enumerate(r.tasks, 1):
                    st.markdown(f"{i}. {t}")
                if not r.tasks:
                    st.success("Bay matches the planogram")
    st.download_button("Area roll-up (CSV)", (tmp / "out" / "area_rollup.csv").read_bytes(), "area_rollup.csv")
    st.download_button("Store tasks (CSV)", (tmp / "out" / "store_tasks.csv").read_bytes(), "store_tasks.csv")
