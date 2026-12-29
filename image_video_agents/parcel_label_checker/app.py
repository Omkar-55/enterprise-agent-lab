"""Streamlit UI: a dispatch-dock gate that checks label photos before carrier pickup.

    streamlit run app.py
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from label_agent.dispatch import DISPATCH, HOLD, RELABEL, check_batch, load_manifest, load_rules
from label_agent.llm import pick_provider
from label_agent.vision import MockVision, default_live_vision

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
S = ROOT / "samples"
st.set_page_config(page_title="Parcel label checker", page_icon="🏷️", layout="wide")
st.title("🏷️ Parcel label checker")
st.caption("Reads each label photo, checks it against the dispatch manifest and clears, relabels or holds the "
           "parcel before the carrier collects it.")

provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider in ("deepseek", "openrouter") else 0)
use_sample = st.sidebar.checkbox("Use the 8 sample parcels", value=True)
sheet = photos = None
if not use_sample:
    sheet = st.file_uploader("Dispatch manifest CSV", type=["csv"])
    photos = st.file_uploader("Label photos", type=["jpg", "jpeg", "png"], accept_multiple_files=True)

if st.button("Check labels", type="primary"):
    if mode.startswith("Mock") and not use_sample:
        st.error("Mock mode replays saved readings for the sample only. Switch to Live for your own parcels.")
        st.stop()
    csv_path, photo_dir = S / "manifest.csv", S / "photos"
    if not use_sample:
        if not sheet or not photos:
            st.error("Upload a manifest and its label photos.")
            st.stop()
        tmp = Path(tempfile.mkdtemp())
        csv_path, photo_dir = tmp / "manifest.csv", tmp / "photos"
        photo_dir.mkdir()
        csv_path.write_bytes(sheet.getbuffer())
        for f in photos:
            (photo_dir / f.name).write_bytes(f.getbuffer())
    vision = MockVision(S / "mock_readings.json") if mode.startswith("Mock") else default_live_vision()
    with st.spinner("Reading labels…"):
        results = check_batch(load_manifest(csv_path), photo_dir, vision, load_rules(ROOT / "rules" / "dispatch_rules.json"))
    m = st.columns(3)
    m[0].metric("Cleared", sum(r.route == DISPATCH for r in results))
    m[1].metric("Relabel at the dock", sum(r.route == RELABEL for r in results))
    m[2].metric("Hold", sum(r.route == HOLD for r in results))
    for r in sorted(results, key=lambda r: [HOLD, RELABEL, DISPATCH].index(r.route)):
        with st.container(border=True):
            left, right = st.columns([1, 2])
            left.image(str(photo_dir / r.parcel.photo))
            right.markdown(f"**{r.parcel.parcel_id}** · `{r.route}` · {r.headline}")
            right.caption(f"{r.parcel.ship_to_name}, {r.parcel.city} {r.parcel.pincode} · {r.parcel.contents} · "
                          f"scale {r.parcel.scale_kg:.2f} kg")
            for f in r.findings:
                right.markdown(f"- {f.message}")
