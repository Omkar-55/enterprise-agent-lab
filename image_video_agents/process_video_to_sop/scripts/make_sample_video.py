"""Generate a synthetic 24-second screen recording of an invoice approval in a
fictional finance portal. All names, amounts and account numbers are made up.

    python scripts/make_sample_video.py  ->  samples/invoice_approval.mp4

Used so the demo and tests never depend on a real company's screens.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, FPS, SECONDS = 1280, 720, 10, 24
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "samples" / "invoice_approval.mp4"

BLUE, GREY, DARK, GREEN, WHITE = (37, 99, 235), (243, 244, 246), (31, 41, 55), (22, 163, 74), (255, 255, 255)
BANK_BOX_PX = (760, 300, 1180, 336)  # x0, y0, x1, y1 of the synthetic bank account line


def font(size: int, bold: bool = False):
    for name in (["DejaVuSans-Bold.ttf"] if bold else ["DejaVuSans.ttf"]):
        for d in ("/usr/share/fonts/truetype/dejavu", "/Library/Fonts", "C:/Windows/Fonts"):
            p = Path(d) / name
            if p.exists():
                return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


F, FB, FS, FH = font(20), font(20, True), font(16), font(28, True)
COMMENT = "Matched PO-7781 and GRN-3310. Qty and price within tolerance."


def chrome(d: ImageDraw.ImageDraw, title: str) -> None:
    d.rectangle([0, 0, W, 60], fill=BLUE)
    d.text((24, 16), "FinOps Portal  ·  Accounts Payable", font=FB, fill=WHITE)
    d.text((1040, 18), "R. Sharma (AP Lead)", font=FS, fill=WHITE)
    d.rectangle([0, 60, 220, H], fill=GREY)
    for i, item in enumerate(["Approval queue", "Vendors", "Payment runs", "Reports"]):
        d.text((24, 90 + i * 40), item, font=F, fill=BLUE if i == 0 else DARK)
    d.text((250, 80), title, font=FH, fill=DARK)


def button(d, xy, label, fill=BLUE):
    d.rounded_rectangle(xy, 8, fill=fill)
    d.text((xy[0] + 16, xy[1] + 10), label, font=FB, fill=WHITE)


def queue(d, approved=False):
    chrome(d, "Invoices awaiting your approval")
    head = ["Invoice", "Vendor", "Amount (INR)", "Due", "Status"]
    xs = [250, 400, 700, 900, 1040]
    for x, h in zip(xs, head):
        d.text((x, 140), h, font=FB, fill=DARK)
    rows = [("INV-1042", "Acme Industrial Supplies", "4,82,500", "30-Dec", "Approved" if approved else "Pending"),
            ("INV-1043", "Nova Logistics", "1,15,000", "02-Jan", "Pending"),
            ("INV-1047", "Brightline Packaging", "68,240", "05-Jan", "Pending")]
    for i, r in enumerate(rows):
        y = 185 + i * 50
        if i == 0 and approved:
            d.rectangle([240, y - 8, 1260, y + 34], fill=(220, 252, 231))
        for x, v in zip(xs, r):
            d.text((x, y), v, font=F, fill=GREEN if v == "Approved" else DARK)


def detail(d, po_matched=False, comment_chars=0, focus_comment=False):
    chrome(d, "INV-1042  ·  Acme Industrial Supplies")
    fields = [("Invoice date", "14-Dec-2026"), ("Amount", "INR 4,82,500.00"), ("GSTIN", "29ABCDE1234F1Z5"),
              ("PO number", "PO-7781" if po_matched else "—")]
    for i, (k, v) in enumerate(fields):
        d.text((250, 140 + i * 40), k, font=F, fill=(107, 114, 128))
        d.text((430, 140 + i * 40), v, font=FB, fill=DARK)
    d.text((760, 140), "Remit to", font=F, fill=(107, 114, 128))
    d.text((760, 180), "Acme Industrial Supplies Pvt Ltd", font=F, fill=DARK)
    d.text((760, 220), "Synthetic Bank, Peenya branch", font=F, fill=DARK)
    d.text((760, 260), "IFSC SYNB0000412", font=F, fill=DARK)
    d.text((BANK_BOX_PX[0], BANK_BOX_PX[1] + 4), "A/c 5010 0234 5678 9012", font=FB, fill=DARK)
    if not po_matched:
        button(d, (250, 330, 420, 376), "Match PO")
    else:
        d.rounded_rectangle((250, 330, 700, 420), 8, fill=(220, 252, 231))
        d.text((266, 342), "3-way match passed", font=FB, fill=GREEN)
        d.text((266, 378), "PO ✓   GRN-3310 ✓   Invoice ✓", font=F, fill=GREEN)
        d.text((250, 450), "Approval comment", font=F, fill=(107, 114, 128))
        d.rectangle((250, 480, 1180, 560), outline=BLUE if focus_comment else (209, 213, 219), width=2, fill=WHITE)
        d.text((262, 494), COMMENT[:comment_chars], font=F, fill=DARK)
        button(d, (250, 590, 380, 636), "Approve", GREEN)
        button(d, (400, 590, 520, 636), "Reject", (220, 38, 38))


def confirm_modal(d):
    detail(d, True, len(COMMENT), False)
    d.rectangle([0, 0, W, H], fill=None)
    d.rounded_rectangle((390, 230, 890, 470), 14, fill=WHITE, outline=DARK, width=2)
    d.text((420, 260), "Approve INV-1042?", font=FH, fill=DARK)
    d.text((420, 310), "INR 4,82,500 will join the next payment run.", font=F, fill=DARK)
    button(d, (420, 390, 560, 436), "Confirm", GREEN)
    button(d, (580, 390, 700, 436), "Cancel", (107, 114, 128))


def toast(d):
    queue(d, approved=True)
    d.rounded_rectangle((760, 620, 1250, 690), 10, fill=DARK)
    d.text((780, 640), "INV-1042 approved · payment run 30-Dec", font=F, fill=WHITE)


# (start_s, screen_fn, cursor_from, cursor_to, click_at_s)
TIMELINE = [
    (0, lambda d, t: queue(d), (700, 600), (300, 195), 2.0),
    (3, lambda d, t: detail(d), (300, 195), (330, 352), 6.0),
    (7, lambda d, t: detail(d, True), (330, 352), (500, 520), 10.0),
    (11, lambda d, t: detail(d, True, min(len(COMMENT), int((t - 11) / 3 * len(COMMENT))), True), (500, 520), (500, 520), None),
    (15, lambda d, t: detail(d, True, len(COMMENT)), (500, 520), (315, 612), 17.0),
    (18, lambda d, t: confirm_modal(d), (315, 612), (490, 412), 20.0),
    (21, lambda d, t: toast(d), (490, 412), (900, 500), None),
]


def frame_at(t: float) -> Image.Image:
    seg = max(i for i, s in enumerate(TIMELINE) if s[0] <= t)
    start, fn, c0, c1, click = TIMELINE[seg]
    end = TIMELINE[seg + 1][0] if seg + 1 < len(TIMELINE) else SECONDS
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    fn(d, t)
    # cursor glides to target over the first 70% of the segment
    k = min(1.0, (t - start) / max(0.1, (end - start) * 0.7))
    cx, cy = c0[0] + (c1[0] - c0[0]) * k, c0[1] + (c1[1] - c0[1]) * k
    if click and abs(t - click) < 0.3:
        d.ellipse((cx - 18, cy - 18, cx + 18, cy + 18), outline=(250, 204, 21), width=4)
    d.polygon([(cx, cy), (cx, cy + 22), (cx + 6, cy + 16), (cx + 14, cy + 22), (cx + 16, cy + 20), (cx + 9, cy + 13), (cx + 17, cy + 13)],
              fill=DARK, outline=WHITE)
    return img


def main() -> int:
    if not shutil.which("ffmpeg"):
        print("ffmpeg is required", file=sys.stderr)
        return 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "28", str(OUT)],
        stdin=subprocess.PIPE,
    )
    for i in range(SECONDS * FPS):
        proc.stdin.write(frame_at(i / FPS).tobytes())
    proc.stdin.close()
    proc.wait()
    x0, y0, x1, y1 = BANK_BOX_PX
    box = [round(y0 / H * 1000), round(x0 / W * 1000), round(y1 / H * 1000), round(x1 / W * 1000)]
    print(f"wrote {OUT} ({OUT.stat().st_size/1e3:.0f} KB); bank account box on 0-1000 grid: {box}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
