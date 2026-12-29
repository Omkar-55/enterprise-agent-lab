"""Draw two architecture diagrams for a fictional bank's AI loan assistant, and record the graph a vision
model should read from each. A is a first draft with design risks; B is the reviewed design.

    python scripts/make_sample_diagrams.py
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H = 1800, 1050
COLORS = {"user": (255, 237, 213), "web": (219, 234, 254), "gateway": (220, 252, 231), "auth": (220, 252, 231),
          "load_balancer": (220, 252, 231), "service": (219, 234, 254), "database": (254, 226, 226),
          "cache": (254, 249, 195), "queue": (254, 249, 195), "llm": (237, 233, 254), "guardrail": (220, 252, 231),
          "monitoring": (229, 231, 235), "external": (237, 233, 254), "storage": (254, 226, 226), "other": (243, 244, 246)}


def font(size, bold=False):
    p = f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def draw(spec) -> Image.Image:
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    d.text((40, 25), spec["title"], font=font(34, True), fill=(31, 41, 55))
    for name, (x0, y0, x1, y1), public in spec["zones"]:
        col = (220, 38, 38) if public else (37, 99, 235)
        for x in range(x0, x1, 24):
            d.line([(x, y0), (min(x + 12, x1), y0)], fill=col, width=3)
            d.line([(x, y1), (min(x + 12, x1), y1)], fill=col, width=3)
        for y in range(y0, y1, 24):
            d.line([(x0, y), (x0, min(y + 12, y1))], fill=col, width=3)
            d.line([(x1, y), (x1, min(y + 12, y1))], fill=col, width=3)
        d.text((x0 + 12, y0 + 8), name, font=font(22, True), fill=col)
    pos = {}
    for n in spec["nodes"]:
        x, y = n["xy"]
        w, h = 230, 96
        pos[n["id"]] = (x, y, w, h)
        if n["type"] == "database":
            d.rectangle((x, y + 14, x + w, y + h - 14), fill=COLORS["database"], outline=(60, 60, 60), width=3)
            d.ellipse((x, y, x + w, y + 28), fill=COLORS["database"], outline=(60, 60, 60), width=3)
            d.arc((x, y + h - 28, x + w, y + h), 0, 180, fill=(60, 60, 60), width=3)
        else:
            d.rounded_rectangle((x, y, x + w, y + h), 14, fill=COLORS[n["type"]], outline=(60, 60, 60), width=3)
        lines = n["label"].split("\n")
        for k, ln in enumerate(lines):
            f = font(21, k == 0)
            d.text((x + (w - d.textlength(ln, font=f)) / 2, y + 22 + k * 28 - (len(lines) - 1) * 6), ln, font=f,
                   fill=(31, 41, 55))
        if n.get("replicas", 1) > 1:
            d.text((x + w - 44, y - 28), f"x{n['replicas']}", font=font(22, True), fill=(21, 128, 61))
    for e in spec["edges"]:
        ax, ay, aw, ah = pos[e["source"]]
        bx, by, bw, bh = pos[e["target"]]
        p0 = (ax + aw / 2, ay + ah / 2)
        p1 = (bx + bw / 2, by + bh / 2)
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        L = math.hypot(dx, dy) or 1
        # clip the line to the box edges
        def edge_pt(c, w, h, ux, uy):
            t = min((w / 2) / abs(ux) if ux else 1e9, (h / 2) / abs(uy) if uy else 1e9)
            return (c[0] + ux * t, c[1] + uy * t)
        s = edge_pt(p0, aw, ah, dx / L, dy / L)
        t = edge_pt(p1, bw, bh, -dx / L, -dy / L)
        dashed = e.get("dashed")
        col = (220, 38, 38) if dashed else (55, 65, 81)
        if dashed:
            n = int(math.hypot(t[0] - s[0], t[1] - s[1]) // 18)
            for k in range(0, n, 2):
                a = (s[0] + (t[0] - s[0]) * k / n, s[1] + (t[1] - s[1]) * k / n)
                b = (s[0] + (t[0] - s[0]) * (k + 1) / n, s[1] + (t[1] - s[1]) * (k + 1) / n)
                d.line([a, b], fill=col, width=3)
        else:
            d.line([s, t], fill=col, width=3)
        ang = math.atan2(t[1] - s[1], t[0] - s[0])
        d.polygon([t, (t[0] - 16 * math.cos(ang - 0.4), t[1] - 16 * math.sin(ang - 0.4)),
                   (t[0] - 16 * math.cos(ang + 0.4), t[1] - 16 * math.sin(ang + 0.4))], fill=col)
        if e.get("label"):
            mx, my = (s[0] + t[0]) / 2, (s[1] + t[1]) / 2
            f = font(18)
            tw = d.textlength(e["label"], font=f)
            d.rectangle((mx - tw / 2 - 4, my - 13, mx + tw / 2 + 4, my + 13), fill="white")
            d.text((mx - tw / 2, my - 11), e["label"], font=f, fill=col)
    return img


A = {
    "title": "Loan assistant v0.1 (draft)",
    "zones": [("Public", (30, 90, 560, 1020), True), ("Private VPC", (600, 90, 1770, 1020), False)],
    "nodes": [
        {"id": "n1", "label": "Customer\nmobile app", "type": "user", "xy": (80, 200), "zone": "Public"},
        {"id": "n2", "label": "Web app", "type": "web", "xy": (80, 520), "zone": "Public"},
        {"id": "n3", "label": "Loan API", "type": "service", "xy": (700, 520), "zone": "Private VPC"},
        {"id": "n4", "label": "Customer DB\n(PAN, income)", "type": "database", "xy": (1150, 800), "zone": "Private VPC", "holds_pii": True},
        {"id": "n5", "label": "LLM API\n(3rd party)", "type": "external", "xy": (1450, 300), "zone": "Private VPC"},
        {"id": "n6", "label": "Docs store", "type": "storage", "xy": (1150, 520), "zone": "Private VPC"},
    ],
    "edges": [
        {"source": "n1", "target": "n2", "label": "HTTPS"},
        {"source": "n2", "target": "n3", "label": "HTTP"},
        {"source": "n2", "target": "n4", "label": "SQL", "dashed": True},
        {"source": "n3", "target": "n4", "label": "SQL"},
        {"source": "n3", "target": "n5", "label": "prompt + customer data"},
        {"source": "n3", "target": "n6", "label": "read"},
    ],
}
B = {
    "title": "Loan assistant v0.2 (reviewed)",
    "zones": [("Public", (30, 90, 560, 1020), True), ("Private VPC", (600, 90, 1770, 1020), False)],
    "nodes": [
        {"id": "n1", "label": "Customer\nmobile app", "type": "user", "xy": (80, 160), "zone": "Public"},
        {"id": "n2", "label": "API gateway\n+ WAF", "type": "gateway", "xy": (80, 520), "zone": "Public", "replicas": 2},
        {"id": "n3", "label": "Auth (OIDC)", "type": "auth", "xy": (80, 800), "zone": "Public", "replicas": 2},
        {"id": "n4", "label": "Load balancer", "type": "load_balancer", "xy": (650, 520), "zone": "Private VPC", "replicas": 2},
        {"id": "n5", "label": "Loan API", "type": "service", "xy": (950, 520), "zone": "Private VPC", "replicas": 3},
        {"id": "n6", "label": "Customer DB\nprimary+replica", "type": "database", "xy": (950, 830), "zone": "Private VPC", "holds_pii": True, "replicas": 2},
        {"id": "n7", "label": "PII redaction", "type": "guardrail", "xy": (1250, 300), "zone": "Private VPC", "replicas": 2},
        {"id": "n8", "label": "LLM API\n(3rd party)", "type": "external", "xy": (1520, 160), "zone": "Private VPC"},
        {"id": "n9", "label": "Monitoring\n+ audit log", "type": "monitoring", "xy": (1400, 830), "zone": "Private VPC"},
        {"id": "n10", "label": "Docs store", "type": "storage", "xy": (1250, 560), "zone": "Private VPC"},
    ],
    "edges": [
        {"source": "n1", "target": "n2", "label": "HTTPS"},
        {"source": "n2", "target": "n3", "label": "token check"},
        {"source": "n2", "target": "n4", "label": "HTTPS"},
        {"source": "n4", "target": "n5", "label": "HTTPS"},
        {"source": "n5", "target": "n6", "label": "SQL/TLS"},
        {"source": "n5", "target": "n7", "label": "prompt"},
        {"source": "n7", "target": "n8", "label": "redacted prompt"},
        {"source": "n5", "target": "n10", "label": "read"},
        {"source": "n5", "target": "n9", "label": "logs"},
    ],
}


def as_reading(spec, public):
    return {"title": spec["title"],
            "nodes": [{"id": n["id"], "label": n["label"].replace("\n", " "), "type": n["type"], "zone": n["zone"],
                       "replicas": n.get("replicas", 1), "holds_pii": n.get("holds_pii", False)} for n in spec["nodes"]],
            "edges": [{"source": e["source"], "target": e["target"], "label": e.get("label", "")} for e in spec["edges"]],
            "public_zones": public}


def main():
    mock = {}
    for name, spec in (("loan_assistant_A.png", A), ("loan_assistant_B.png", B)):
        draw(spec).save(ROOT / "samples" / name)
        mock[name] = as_reading(spec, ["Public"])
    (ROOT / "samples" / "mock_diagrams.json").write_text(json.dumps(
        {"_note": "The graph a vision model should read from each diagram, written by the generator.", **mock}, indent=1))
    print("wrote 2 diagrams and samples/mock_diagrams.json")


if __name__ == "__main__":
    main()
