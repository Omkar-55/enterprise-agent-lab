"""Write the outputs a catalog team actually uses: a review CSV, a copy feed, and an HTML gallery."""
from __future__ import annotations

import base64
import csv
import html
import io
from pathlib import Path

from PIL import Image

from .pipeline import AUTO_FIXED, NEEDS_HUMAN, PASS, RunSummary

COLORS = {PASS: "#15803d", AUTO_FIXED: "#2563eb", NEEDS_HUMAN: "#b45309"}


def _thumb(path: Path, px: int = 220) -> str:
    img = Image.open(path).convert("RGB")
    img.thumbnail((px, px))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def write_reports(summary: RunSummary, out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    review = out / "review_queue.csv"
    with review.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["sku", "channel", "status", "issues", "next_actions", "detected_color", "model_color", "fixed_image"])
        for r in summary.results:
            w.writerow([r.sku.sku, r.sku.channel, r.status, " | ".join(f"{i.code}: {i.message}" for i in r.all_issues),
                        " | ".join(r.actions), r.detected_color, r.vision.primary_color if r.vision else "",
                        r.fixed_image.relative_to(out).as_posix() if r.fixed_image else ""])

    feed = out / "copy_feed.csv"
    with feed.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["sku", "seo_title", "alt_text", "bullet_1", "bullet_2", "bullet_3", "publish_ready"])
        for r in summary.results:
            if not r.vision:
                continue
            b = (r.vision.bullets + ["", "", ""])[:3]
            w.writerow([r.sku.sku, r.vision.seo_title, r.vision.alt_text, *b, r.status != NEEDS_HUMAN])

    e = html.escape
    c = summary.counts
    cost = f"${summary.cost_usd:.4f}" if summary.cost_usd is not None else "n/a"
    cards = []
    for r in summary.results:
        before = f'<img src="{_thumb(r.image)}">' if r.image.exists() else "<div class=miss>missing</div>"
        after = f'<div class=arrow>→</div><img src="{_thumb(r.fixed_image)}">' if r.fixed_image else ""
        issues = "".join(f"<li><code>{e(i.code)}</code> {e(i.message)}</li>" for i in r.all_issues) or "<li>No issues</li>"
        acts = "".join(f"<li>{e(a)}</li>" for a in r.actions)
        copy = (f"<p class=copy><b>{e(r.vision.seo_title)}</b><br><i>alt:</i> {e(r.vision.alt_text)}</p>"
                if r.vision else "")
        cards.append(f"""<div class=card><div class=head><b>{e(r.sku.sku)}</b> · {e(r.sku.title)}
<span class=badge style="background:{COLORS[r.status]}">{r.status}</span></div>
<div class=imgs>{before}{after}</div>{copy}<ul>{issues}</ul>{'<b>Next:</b><ul>' + acts + '</ul>' if acts else ''}</div>""")
    page = out / "report.html"
    page.write_text(f"""<!doctype html><html><head><meta charset=utf-8><title>Catalog image QA</title><style>
body{{font-family:system-ui,sans-serif;margin:2rem;color:#1f2937}} .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(520px,1fr));gap:1rem}}
.card{{border:1px solid #e5e7eb;border-radius:12px;padding:1rem}} .badge{{color:#fff;border-radius:999px;padding:.15rem .6rem;font-size:.8rem;margin-left:.5rem}}
.imgs{{display:flex;align-items:center;gap:.5rem;margin:.5rem 0}} .imgs img{{border:1px solid #e5e7eb;border-radius:6px}}
.arrow{{font-size:1.6rem;color:#6b7280}} code{{background:#f3f4f6;padding:0 .25rem;border-radius:4px}} .copy{{font-size:.9rem}} li{{font-size:.85rem}}
</style></head><body><h1>Catalog image QA</h1>
<p>{len(summary.results)} SKUs · <b style="color:{COLORS[PASS]}">{c[PASS]} pass</b> · <b style="color:{COLORS[AUTO_FIXED]}">{c[AUTO_FIXED]} auto-fixed</b> ·
<b style="color:{COLORS[NEEDS_HUMAN]}">{c[NEEDS_HUMAN]} need a human</b> · model <code>{e(summary.model)}</code> · est. cost {cost}</p>
<div class=grid>{''.join(cards)}</div></body></html>""")
    return {"review_queue": review, "copy_feed": feed, "report": page}
