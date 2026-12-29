"""Streamlit UI: a returns desk that grades items from customer photos.

    streamlit run app.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from returns_agent.grading import (AUTO, HOLD, ON_RECEIPT, REVIEW, grade_returns, load_policy, load_products,
                                   load_returns)
from returns_agent.llm import pick_provider
from returns_agent.vision import MockVision, default_live_vision

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
S = ROOT / "samples"
st.set_page_config(page_title="Returns photo grader", page_icon="📦", layout="wide")
st.title("📦 Returns photo grader")
st.caption("Grades returned items from the customer's photo, sets the refund and where the item goes next. "
           "It never rejects a return on its own.")

provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider in ("deepseek", "openrouter") else 0)
use_sample = st.sidebar.checkbox("Use the 6 sample returns", value=True)
sheet = photos = None
if not use_sample:
    st.info("Your returns CSV must use SKUs from samples/products.csv, or replace that file and the catalog folder.")
    sheet = st.file_uploader("Returns CSV", type=["csv"])
    photos = st.file_uploader("Customer photos", type=["jpg", "jpeg", "png"], accept_multiple_files=True)

if st.button("Grade returns", type="primary"):
    if mode.startswith("Mock") and not use_sample:
        st.error("Mock mode replays saved assessments for the sample only. Switch to Live for your own returns.")
        st.stop()
    csv_path, photo_dir = S / "returns.csv", S / "photos"
    if not use_sample:
        if not sheet or not photos:
            st.error("Upload a returns CSV and its photos.")
            st.stop()
        tmp = Path(tempfile.mkdtemp())
        csv_path, photo_dir = tmp / "returns.csv", tmp / "photos"
        photo_dir.mkdir()
        csv_path.write_bytes(sheet.getbuffer())
        for f in photos:
            (photo_dir / f.name).write_bytes(f.getbuffer())
    vision = MockVision(S / "mock_assessments.json") if mode.startswith("Mock") else default_live_vision()
    with st.spinner("Grading…"):
        results = grade_returns(load_returns(csv_path), load_products(S / "products.csv"), photo_dir, S / "catalog",
                                vision, load_policy(ROOT / "rules" / "returns_policy.json"))
    m = st.columns(4)
    for col, k, label in zip(m, [AUTO, ON_RECEIPT, REVIEW, HOLD],
                             ["Auto refund", "Refund on receipt", "Human review", "Hold"]):
        col.metric(label, sum(r.decision == k for r in results))
    st.metric("Expected resale recovery (INR)", f"{sum(r.recovery_inr for r in results):,.0f}")
    for r in results:
        with st.container(border=True):
            left, right = st.columns([1, 2])
            left.image(str(photo_dir / r.ret.photos[0]))
            money = "refund on hold" if r.decision == HOLD else f"refund INR {r.refund_inr:,.0f}"
            right.markdown(f"**{r.ret.return_id}** · {r.product.name} · `{r.decision}` · grade **{r.grade}** · {money}")
            right.caption(f"Reason given: {r.ret.reason} · next: {r.disposition}")
            for x in r.reasons:
                right.markdown(f"- {x}")
