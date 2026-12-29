"""Draws img/og.png, the 1200x627 picture LinkedIn and others show when the site's link is pasted.

    python make_og.py

Uses Pillow and the Inter font if it's installed (falls back to Pillow's default font).
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
W, H = 1200, 627


def font(weight: str, size: int):
    for p in (f"/usr/share/fonts/opentype/inter/Inter-{weight}.otf", f"/Library/Fonts/Inter-{weight}.otf"):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def main() -> None:
    img = Image.new("RGB", (W, H), "#f6f7f9")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 8], fill="#2f5bea")
    d.text((64, 70), "Generative UI agents", font=font("SemiBold", 30), fill="#2f5bea")
    d.multiline_text((64, 120), "Agents that answer with\nan interface, not just text", font=font("Bold", 46),
                     fill="#1c2330", spacing=10)
    n = sum(1 for r in HERE.parent.glob("*/requirements.txt") if r.parent.name != HERE.name)
    d.multiline_text((64, 270), f"{n} enterprise demos on A2UI, Google's\nopen protocol for agent-generated UI.\nFour to click through, no install."
                                "", font=font("Regular", 26), fill="#5d6777", spacing=10)
    d.text((64, 520), "github.com/Omkar-55/enterprise-agent-lab", font=font("Medium", 24), fill="#1c2330")
    shot = Image.open(HERE / "img" / "roadmap_planner_agent.png").convert("RGB")
    shot.thumbnail((430, 600))
    x, y = W - shot.width - 48, 110
    d.rounded_rectangle([x - 2, y - 2, x + shot.width + 2, y + shot.height + 2], radius=14, outline="#e2e6ec", width=3)
    img.paste(shot, (x, y))
    img.save(HERE / "img" / "og.png", optimize=True)


if __name__ == "__main__":
    main()
