"""Streamlit UI: upload a SKU sheet and images, get a review queue, fixed images and copy.

    streamlit run app.py
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import streamlit as st

from catalog_agent.pipeline import AUTO_FIXED, NEEDS_HUMAN, PASS, run
from catalog_agent.report import write_reports
from catalog_agent.vision import MockVision, default_live_backend

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
st.set_page_config(page_title="Catalog image agent", page_icon="🛍️", layout="wide")
st.title("🛍️ Catalog image agent")
st.caption("Checks product images against channel rules, fixes what it can for free, and writes alt text and titles.")

from catalog_agent.llm import pick_provider  # noqa: E402

provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider else 0)
st.sidebar.caption(f"Provider: {provider or 'none (add a key to .env)'}")
use_sample = st.sidebar.checkbox("Use the sample catalog (6 SKUs)", value=True)

sheet = images = None
if not use_sample:
    sheet = st.file_uploader("SKU sheet (CSV)", type=["csv"])
    images = st.file_uploader("Product images", type=["jpg", "jpeg", "png", "webp"], accept_multiple_files=True)

if st.button("Run checks", type="primary"):
    if mode.startswith("Mock") and not use_sample:
        st.error("Mock mode replays saved responses for the sample only. Switch to Live for your own catalog.")
        st.stop()
    tmp = Path(tempfile.mkdtemp())
    if use_sample:
        csv_path, img_dir = ROOT / "samples" / "skus.csv", ROOT / "samples" / "images"
    else:
        if not sheet or not images:
            st.error("Upload a SKU sheet and at least one image.")
            st.stop()
        csv_path, img_dir = tmp / "skus.csv", tmp / "images"
        img_dir.mkdir()
        csv_path.write_bytes(sheet.getbuffer())
        for f in images:
            (img_dir / f.name).write_bytes(f.getbuffer())
    backend = MockVision(ROOT / "samples" / "mock_vision.json") if mode.startswith("Mock") else default_live_backend()
    with st.spinner("Checking images…"):
        s = run(csv_path, img_dir, tmp / "out", backend, ROOT / "rules" / "channels.json")
        paths = write_reports(s, tmp / "out")
    c = s.counts
    m = st.columns(4)
    m[0].metric("Pass", c[PASS])
    m[1].metric("Auto-fixed", c[AUTO_FIXED])
    m[2].metric("Need a human", c[NEEDS_HUMAN])
    m[3].metric("Est. cost", f"${s.cost_usd:.4f}" if s.cost_usd is not None else "n/a")
    for r in s.results:
        with st.container(border=True):
            st.markdown(f"**{r.sku.sku}** · {r.sku.title} · `{r.status}`")
            cols = st.columns([1, 1, 2])
            if r.image.exists():
                cols[0].image(str(r.image), caption="Original")
            if r.fixed_image:
                cols[1].image(str(r.fixed_image), caption="Auto-fixed")
            with cols[2]:
                for i in r.all_issues:
                    st.markdown(f"- `{i.code}` {i.message}")
                for a in r.actions:
                    st.markdown(f"➡️ {a}")
                if r.vision:
                    st.caption(f"Title: {r.vision.seo_title}")
                    st.caption(f"Alt: {r.vision.alt_text}")
    st.download_button("Review queue (CSV)", paths["review_queue"].read_bytes(), "review_queue.csv")
    st.download_button("Copy feed (CSV)", paths["copy_feed"].read_bytes(), "copy_feed.csv")
    st.download_button("HTML report", paths["report"].read_bytes(), "report.html", "text/html")
