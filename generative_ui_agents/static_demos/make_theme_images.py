"""Copies one or two featured images from each of the other theme folders into img/themes/, at web size.

    python make_theme_images.py

The other folders are left as they are. Screenshots become 960-px-wide JPEGs; GIFs are copied unchanged
(they are already 760 px wide). Run it again when a featured image changes in its own folder.
"""

import shutil
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = HERE / "img" / "themes"

IMAGES = {
    "order_support_voice_desk.jpg": "voice_agents/order_support_voice_desk/docs/screenshot.png",
    "lpg_refill_hinglish_line.jpg": "voice_agents/lpg_refill_hinglish_line/docs/screenshot.png",
    "invoice_entry_agent.gif": "computer_use_agents/invoice_entry_agent/docs/run.gif",
    "access_provisioning_agent.gif": "computer_use_agents/access_provisioning_agent/docs/run.gif",
    "claim_photo_triage.jpg": "image_video_agents/claim_photo_triage/evals/attack_examples.png",
    "dashboard_qa_agent.jpg": "image_video_agents/dashboard_qa_agent/example_output/contact_sheet.png",
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, src in IMAGES.items():
        src_path, dst = REPO / src, OUT / name
        if name.endswith(".gif"):
            shutil.copyfile(src_path, dst)
            continue
        im = Image.open(src_path).convert("RGB")
        im.thumbnail((960, 2000))
        im.save(dst, quality=82, optimize=True, progressive=True)
    print("Wrote", ", ".join(IMAGES))


if __name__ == "__main__":
    main()
