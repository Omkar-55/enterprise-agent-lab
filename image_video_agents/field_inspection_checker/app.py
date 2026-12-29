"""Streamlit UI: review technicians' job photos before jobs close.

    streamlit run app.py
"""
from __future__ import annotations

from pathlib import Path

import streamlit as st

from inspect_agent.check import ACCEPT, AUDIT, RETURN, check_jobs, load_jobs, load_rules
from inspect_agent.llm import pick_provider
from inspect_agent.vision import MockVision, default_live_vision

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
st.set_page_config(page_title="Field inspection checker", page_icon="🔧", layout="wide")
st.title("🔧 Field inspection checker")
st.caption("Checks every job's photos against the checklist, the job sheet, the site location and the job time.")
provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider in ("deepseek", "openrouter") else 0)
st.sidebar.caption("This UI runs on the sample jobs. Use the CLI for your own jobs CSV and photos.")

if st.button("Review sample jobs", type="primary"):
    rules = load_rules(ROOT / "rules" / "checklists.json")
    vision = MockVision(ROOT / "samples" / "mock_readings.json") if mode.startswith("Mock") else default_live_vision()
    with st.spinner("Checking photos…"):
        results = check_jobs(load_jobs(ROOT / "samples" / "jobs.csv"), ROOT / "samples" / "photos", vision, rules)
    m = st.columns(3)
    m[0].metric("Accept", sum(r.verdict == ACCEPT for r in results))
    m[1].metric("Return to technician", sum(r.verdict == RETURN for r in results))
    m[2].metric("Audit", sum(r.verdict == AUDIT for r in results))
    for r in results:
        with st.container(border=True):
            st.markdown(f"**{r.job.job_id}** · {r.job.site_id} · {r.job.technician} · `{r.verdict}`")
            cols = st.columns(4)
            for k, (shot, name) in enumerate(r.checklist.items()):
                if name:
                    cols[k].image(str(ROOT / "samples" / "photos" / name), caption=shot.replace("_", " "))
                else:
                    cols[k].error(f"Missing: {shot.replace('_', ' ')}")
            for x in r.findings:
                if x.level != "info":
                    st.markdown(f"- {x.message}")
