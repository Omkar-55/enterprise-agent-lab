"""Design review write-up: risk register, the graph as read (Mermaid, renders on GitHub), and JSON."""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .review import Risk, risk_score, to_mermaid
from .schemas import Diagram

SEV_RGB = {"critical": (127, 29, 29), "high": (185, 28, 28), "medium": (180, 83, 9), "low": (75, 85, 99)}


def _font(size, bold=False):
    p = f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def _wrap(d, text, font, width):
    lines, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}".strip()
        if d.textlength(t, font=font) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + [cur]


def risk_card(image: Path, dg: Diagram, risks: list[Risk], out: Path, max_risks: int = 7) -> Path:
    """One picture for a review board: the diagram as submitted next to the risks found in it."""
    src = Image.open(image).convert("RGB")
    src.thumbnail((900, 700))
    pw = 640
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    blocks = []
    for r in risks[:max_risks]:
        lines = _wrap(probe, r.title, _font(17, True), pw - 150)[:2]
        ev = _wrap(probe, r.evidence, _font(14), pw - 60)[:2]
        blocks.append((r, lines, ev, 26 * len(lines) + 20 * len(ev) + 26))
    H = max(src.height + 90, 110 + sum(b[3] for b in blocks) + 40)
    img = Image.new("RGB", (src.width + pw + 60, H), "white")
    d = ImageDraw.Draw(img)
    d.text((20, 18), f"Design review · {dg.title or image.name}", font=_font(24, True), fill=(17, 24, 39))
    img.paste(src, (20, 70))
    d.rectangle((20, 70, 20 + src.width - 1, 70 + src.height - 1), outline=(226, 232, 240), width=2)
    x = src.width + 50
    counts = {s: sum(r.severity == s for r in risks) for s in SEV_RGB}
    d.text((x, 74), f"Risk score {risk_score(risks)} · " + " · ".join(f"{n} {s}" for s, n in counts.items() if n),
           font=_font(18, True), fill=(17, 24, 39))
    y = 112
    if not risks:
        d.text((x, y), "No risks found by these rules.", font=_font(16), fill=(21, 128, 61))
    for r, lines, ev, h in blocks:
        bw = d.textlength(r.severity.upper(), font=_font(13, True)) + 16
        d.rounded_rectangle((x, y + 2, x + bw, y + 24), 10, fill=SEV_RGB[r.severity])
        d.text((x + 8, y + 6), r.severity.upper(), font=_font(13, True), fill="white")
        for k, line in enumerate(lines):
            d.text((x + bw + 10, y + 2 + 26 * k), line, font=_font(17, True), fill=(17, 24, 39))
        for k, line in enumerate(ev):
            d.text((x + bw + 10, y + 4 + 26 * len(lines) + 20 * k), line, font=_font(14), fill=(75, 85, 99))
        y += h
    if len(risks) > max_risks:
        d.text((x, y), f"+ {len(risks) - max_risks} more in the review", font=_font(14), fill=(75, 85, 99))
    img.save(out, optimize=True)
    return out


def write_review(image: Path, dg: Diagram, risks: list[Risk], run_info: dict, out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = image.stem
    counts = {s: sum(r.severity == s for r in risks) for s in ("critical", "high", "medium", "low")}
    md = [f"# Design review · {dg.title or image.name}", "",
          f"**Risk score {risk_score(risks)}** · {counts['critical']} critical · {counts['high']} high · "
          f"{counts['medium']} medium · {counts['low']} low", "",
          f"Source diagram: `{image.name}`. Check the graph below first: it is what the model read from the image, "
          "and every risk is computed from it.", "",
          f"![Risk card]({stem}_risk_card.png)", "",
          "## The graph as read (risky components in red)", "", "```mermaid", to_mermaid(dg, risks), "```", ""]
    if risks:
        md += ["## Risk register", "", "| Severity | Risk | Evidence | Recommendation |", "|---|---|---|---|"]
        md += [f"| {r.severity} | {r.title} | {r.evidence} | {r.recommendation} |" for r in risks]
    else:
        md += ["## Risk register", "", "No risks found by these rules. That is not a security sign-off: "
               "threat modelling, data residency and cost still need a human review."]
    c = run_info.get("cost_usd")
    md += ["", f"<sub>model `{run_info['model']}`" + (f" · est. ${c:.4f}" if c is not None else "") + "</sub>"]
    md_path = out_dir / f"{stem}_review.md"
    md_path.write_text("\n".join(md) + "\n")
    js = out_dir / f"{stem}_review.json"
    js.write_text(json.dumps({"graph": dg.model_dump(), "risks": [r.__dict__ for r in risks],
                              "risk_score": risk_score(risks), **run_info}, indent=2))
    card = risk_card(image, dg, risks, out_dir / f"{stem}_risk_card.png")
    return {"markdown": md_path, "json": js, "card": card}
