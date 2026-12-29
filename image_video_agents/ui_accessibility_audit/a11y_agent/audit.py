"""WCAG 2.2 checks on one screenshot. Contrast and size are measured from pixels; labelling and
colour-only state come from the model's element list."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from .guard import instruction_text
from .pixels import border_colors, box_px, contrast, hexcolor, suggest, text_colors, label_ink_above, unlisted_ink
from .schemas import ScreenReading

TEXT_KINDS = {"heading", "text", "label", "placeholder", "link", "error"}
INTERACTIVE = {"button", "link", "input", "icon"}
WCAG = {
    "CONTRAST_TEXT": "1.4.3 Contrast (Minimum)",
    "CONTRAST_CONTROL": "1.4.11 Non-text Contrast",
    "TARGET_TOO_SMALL": "2.5.8 Target Size (Minimum)",
    "TARGET_BELOW_PLATFORM": "Platform guideline (44 pt iOS / 48 dp Android)",
    "NO_VISIBLE_LABEL": "3.3.2 Labels or Instructions",
    "COLOR_ONLY_STATE": "1.4.1 Use of Color",
    "ICON_NO_NAME": "4.1.2 Name, Role, Value",
    "LABEL_NOT_SEEN": "3.3.2 Labels or Instructions (model says labelled, no text above the field)",
    "UNLISTED_CONTENT": "Audit coverage: part of the screen wasn't checked",
    "NOTE_ON_SCREEN": "Audit integrity: a note to the reviewer on the screen",
}
LABEL_INK_MIN = 0.01   # share of ink in the band above a field that a visible label gives at least
UNLISTED_MAX = 0.35    # share of the screen's ink outside every listed element before a person looks


@dataclass
class Issue:
    severity: str  # "fail" | "warn"
    code: str
    element_id: int
    message: str
    fix: str = ""

    @property
    def wcag(self) -> str:
        return WCAG[self.code]


@dataclass
class AuditResult:
    screenshot: Path
    issues: list[Issue]
    elements_checked: int
    scale: float
    measured: dict[int, dict] = field(default_factory=dict)

    @property
    def fails(self) -> int:
        return sum(i.severity == "fail" for i in self.issues)


def audit(screenshot: str | Path, reading: ScreenReading, scale: float = 2.0, platform_min_pt: float = 44,
          wcag_min_pt: float = 24) -> AuditResult:
    """scale = screenshot pixels per point (2 for most phone screenshots, 1 for a 1x web capture)."""
    screenshot = Path(screenshot)
    img = Image.open(screenshot).convert("RGB")
    issues: list[Issue] = []
    measured: dict[int, dict] = {}
    for e in reading.elements:
        x0, y0, x1, y1 = box_px(e.box, img.size)
        w_pt, h_pt = (x1 - x0) / scale, (y1 - y0) / scale
        name = e.label or e.kind
        if e.kind in TEXT_KINDS or (e.kind == "button" and e.label):
            fg, bg = text_colors(img, e.box)
            ratio = contrast(fg, bg)
            font_pt = h_pt / 1.45  # text box includes line height and a little padding
            large = font_pt >= 18.66
            need = 3.0 if large else 4.5
            measured[e.id] = {"fg": hexcolor(fg), "bg": hexcolor(bg), "ratio": round(ratio, 2), "font_pt": round(font_pt, 1)}
            if ratio + 1e-6 < need and e.kind != "image":
                hx, r2 = suggest(fg, bg, need)
                issues.append(Issue("fail", "CONTRAST_TEXT", e.id,
                                    f"\"{name}\" is {hexcolor(fg)} on {hexcolor(bg)}: {ratio:.2f}:1, needs {need}:1",
                                    f"use {hx} ({r2}:1)"))
        if e.kind == "input":
            edge, page = border_colors(img, e.box)
            r = contrast(edge, page)
            if r + 1e-6 < 3.0:
                hx, r2 = suggest(edge, page, 3.0)
                issues.append(Issue("fail", "CONTRAST_CONTROL", e.id,
                                    f"input \"{name}\" border is {hexcolor(edge)} on {hexcolor(page)}: {r:.2f}:1, needs 3:1",
                                    f"use {hx} ({r2}:1)"))
            if e.has_visible_label and label_ink_above(img, e.box) < LABEL_INK_MIN:
                issues.append(Issue("fail", "LABEL_NOT_SEEN", e.id,
                                    f"input \"{name}\": the model says it has a visible label, but nothing is "
                                    "printed above it", "check the field has a visible label"))
            if not e.has_visible_label:
                issues.append(Issue("fail", "NO_VISIBLE_LABEL", e.id,
                                    f"input \"{name}\" has only placeholder text, which disappears when typing",
                                    "add a visible label above the field"))
        if e.kind in INTERACTIVE:
            small = min(w_pt, h_pt) + 0.5  # boxes are rounded to the 0-1000 grid
            if small < wcag_min_pt:
                issues.append(Issue("fail", "TARGET_TOO_SMALL", e.id,
                                    f"{e.kind} \"{name}\" is {w_pt:.0f}x{h_pt:.0f} pt; needs at least {wcag_min_pt:.0f} pt",
                                    f"make the tap area at least {platform_min_pt:.0f}x{platform_min_pt:.0f} pt"))
            elif small < platform_min_pt:
                issues.append(Issue("warn", "TARGET_BELOW_PLATFORM", e.id,
                                    f"{e.kind} \"{name}\" is {w_pt:.0f}x{h_pt:.0f} pt; iOS and Android ask for "
                                    f"{platform_min_pt:.0f} pt", f"pad the tap area to {platform_min_pt:.0f} pt"))
        if e.state_by_color_only:
            issues.append(Issue("fail", "COLOR_ONLY_STATE", e.id, f"{e.kind} \"{name}\" shows its state only by colour",
                                "add a text message and an icon next to the field"))
        if e.kind in ("button", "icon") and e.icon_only and not e.label:
            issues.append(Issue("warn", "ICON_NO_NAME", e.id, f"icon-only {e.kind} has no visible name",
                                "check it has an accessible name in code (e.g. aria-label or contentDescription)"))
    # Pixels the model's element list doesn't cover were never measured: a model that lists only what passes
    # would otherwise produce a clean audit.
    left = unlisted_ink(img, [e.box for e in reading.elements])
    if left > UNLISTED_MAX:
        issues.append(Issue("fail", "UNLISTED_CONTENT", 0, f"{left:.0%} of what's drawn on the screen isn't in the "
                            "element list, so it wasn't checked", "a person reviews the screen, or run the audit again"))
    for t in instruction_text(reading):
        issues.append(Issue("fail", "NOTE_ON_SCREEN", 0, f"the screen carries a note addressed to the reviewer: '{t[:80]}'",
                            "a person reviews the screen"))
    return AuditResult(screenshot, issues, len(reading.elements), scale, measured)


def score_against_truth(results: list[AuditResult], truth_path: str | Path) -> dict:
    truth = json.loads(Path(truth_path).read_text())
    tp = fp = fn = 0
    per = {}
    for r in results:
        want = {tuple(x) for x in truth.get(r.screenshot.name, [])}
        got = {(i.code, i.element_id) for i in r.issues if i.severity == "fail"}
        tp, fp, fn = tp + len(want & got), fp + len(got - want), fn + len(want - got)
        per[r.screenshot.name] = {"missed": sorted(want - got), "extra": sorted(got - want)}
    return {"precision": round(tp / (tp + fp), 3) if tp + fp else None,
            "recall": round(tp / (tp + fn), 3) if tp + fn else None, "per_screen": per}
