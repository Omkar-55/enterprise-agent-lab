"""Generate synthetic weekly-sales dashboard screenshots and their source data. All figures are made up.

python scripts/make_sample_dashboards.py
"""
from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
BLUE = (37, 99, 235)
F = "/usr/share/fonts/truetype/dejavu/DejaVuSans{}.ttf"


def font(size, bold=False):
    p = F.format("-Bold" if bold else "")
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


THIS = {"North": (1.32, 16800, 1010), "South": (1.41, 17900, 1090), "East": (0.92, 12100, 760), "West": (1.17, 14440, 875)}
LAST = {"North": (1.25, 16100, 990), "South": (1.36, 17200, 1050), "East": (0.95, 12400, 780), "West": (1.10, 13900, 850)}


def totals(d, regions=None):
    regions = regions or list(d)
    rev = sum(d[r][0] for r in regions)
    orders = sum(d[r][1] for r in regions)
    rr = 100 * sum(d[r][2] for r in regions) / orders
    return rev, orders, rr


def dashboard(period, kpi_text, bars, y_min=0.0, y_max=1.6, draw_value=None, footer="Data refreshed 22 Dec 2026, 06:00"):
    """bars: {region: value}; draw_value overrides the bar height for one region (label stays)."""
    W, H = 1280, 760
    img = Image.new("RGB", (W, H), (248, 250, 252))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 70), fill=(15, 23, 42))
    d.text((32, 18), "Northwind Retail · Weekly sales", font=font(28, True), fill="white")
    d.text((W - 32, 26), period, font=font(20), fill=(203, 213, 225), anchor="ra")
    for i, (name, val) in enumerate(kpi_text):
        x = 32 + i * 412
        d.rounded_rectangle((x, 96, x + 392, 206), 12, fill="white", outline=(226, 232, 240), width=2)
        d.text((x + 22, 112), name, font=font(20), fill=(71, 85, 105))
        d.text((x + 22, 144), val, font=font(40, True), fill=(15, 23, 42))
    # chart card
    d.rounded_rectangle((32, 232, W - 32, H - 60), 12, fill="white", outline=(226, 232, 240), width=2)
    d.text((56, 250), "Revenue by region (₹ Cr)", font=font(22, True), fill=(15, 23, 42))
    x0, x1, yb, yt = 140, W - 80, H - 120, 320
    steps = 4
    for k in range(steps + 1):
        v = y_min + (y_max - y_min) * k / steps
        yy = yb - (yb - yt) * k / steps
        d.line((x0, yy, x1, yy), fill=(226, 232, 240), width=1)
        d.text((x0 - 14, yy), f"{v:.1f}", font=font(16), fill=(100, 116, 139), anchor="rm")
    slot = (x1 - x0) / max(len(bars), 1)
    for i, (region, v) in enumerate(bars.items()):
        hv = draw_value.get(region, v) if draw_value else v
        h = (yb - yt) * (hv - y_min) / (y_max - y_min)
        bx = x0 + i * slot + slot * 0.25
        d.rectangle((bx, yb - h, bx + slot * 0.5, yb), fill=BLUE)
        d.text((bx + slot * 0.25, yb - h - 8), f"{v:.2f}", font=font(18, True), fill=(15, 23, 42), anchor="mb")
        d.text((bx + slot * 0.25, yb + 12), region, font=font(18), fill=(71, 85, 105), anchor="ma")
    d.line((x0, yb, x1, yb), fill=(100, 116, 139), width=2)
    d.text((32, H - 40), footer, font=font(16), fill=(100, 116, 139))
    return img


def kpis(rev, orders, rr, rr_fmt="{:.1f}%"):
    return [("Revenue", f"₹ {rev:.2f} Cr"), ("Orders", f"{orders:,}"), ("Return rate", rr_fmt.format(rr))]


def main():
    out = ROOT / "samples" / "screens"
    out.mkdir(parents=True, exist_ok=True)
    for name, data in (("week_2026-12-21", THIS), ("week_2026-12-14", LAST)):
        with open(ROOT / "samples" / "source" / f"{name}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["region", "revenue_cr", "orders", "returns"])
            for r, (rev, o, ret) in data.items():
                w.writerow([r, rev, o, ret])
    period, old_period = "15-21 Dec 2026", "8-14 Dec 2026"
    t, l = totals(THIS), totals(LAST)
    this_bars = {r: v[0] for r, v in THIS.items()}
    screens = {
        "DSH-01": dashboard(period, kpis(*t), this_bars),
        "DSH-02": dashboard(old_period, kpis(*l), {r: v[0] for r, v in LAST.items()},
                            footer="Data refreshed 15 Dec 2026, 06:00"),             # refresh failed: last week's
        "DSH-03": dashboard(period, kpis(*t), this_bars, y_min=0.8, y_max=1.6),       # truncated axis
        "DSH-04": dashboard(period, kpis(*t), this_bars, draw_value={"North": 0.92}),  # label typed over, bar is wrong
        "DSH-05": dashboard(period, kpis(*totals(THIS, ["North", "South", "East"])),
                            {r: this_bars[r] for r in ("North", "South", "East")}),   # region filter left on
        "DSH-06": dashboard(period, kpis(t[0], t[1], t[2] / 10), this_bars),          # % format bug: 0.6% not 6.1%
    }
    for k, im in screens.items():
        im.save(out / f"{k}.png", optimize=True)
    with open(ROOT / "samples" / "dashboards.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["dashboard_id", "image", "expected_period", "source", "previous_source"])
        for k in screens:
            w.writerow([k, f"{k}.png", period, "source/week_2026-12-21.csv", "source/week_2026-12-14.csv"])
    print("wrote", len(screens), "dashboards")


if __name__ == "__main__":
    main()
