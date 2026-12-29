"""Outputs a team uses after the meeting: a ticket import CSV, a summary to post, and the annotated board."""
from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .actions import AMBIGUOUS, CHECK_DATE, NEEDS_DATE, NEEDS_OWNER, READY, BoardResult

COLORS = {READY: (21, 128, 61), NEEDS_OWNER: (185, 28, 28), AMBIGUOUS: (180, 83, 9), NEEDS_DATE: (180, 83, 9),
          CHECK_DATE: (180, 83, 9)}
ASK = {NEEDS_OWNER: "Who owns this?", AMBIGUOUS: "Which {}?", NEEDS_DATE: "By when?", CHECK_DATE: "Confirm the date"}


def _font(size, bold=True):
    p = f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def ask(a) -> str:
    if a.status == AMBIGUOUS:
        return "Which one: " + " or ".join(p.name for p in a.candidates) + "?"
    return ASK.get(a.status, "")


def annotate(res: BoardResult, photo: Path, out: Path) -> Path:
    img = Image.open(photo).convert("RGB")
    d = ImageDraw.Draw(img)
    W, H = img.size
    action_notes = [n for n in res.reading.notes if n.x is not None and n.column == "Actions"]
    def nearest(n):
        return min(res.blobs, key=lambda b: (b.centre[0] / W - n.x) ** 2 + (b.centre[1] / H - n.y) ** 2)

    def tag(box, text, colour, width=7):
        x0, y0, x1, y1 = box
        d.rectangle((x0 - 6, y0 - 6, x1 + 6, y1 + 6), outline=colour, width=width)
        tw = d.textlength(text, font=_font(22)) + 18
        lx = min(x0 - 6, W - tw - 4)
        d.rectangle((lx, y1 - 30, lx + tw, y1 + 6), fill=colour)
        d.text((lx + 9, y1 - 27), text, font=_font(22), fill="white")

    for a in res.actions:
        for k, text in enumerate([a.summary] + a.merged_from):
            n = next((n for n in action_notes if n.text == text), None)
            if n is None:
                continue
            if k == 0:
                tag(nearest(n).box, f"{a.item_id} {a.status.replace('_', ' ')}", COLORS[a.status])
            else:
                tag(nearest(n).box, f"merged into {a.item_id}", (100, 116, 139), 4)
    for col, b in res.unread:
        x0, y0, x1, y1 = b.box
        for k in range(x0 - 8, x1 + 8, 28):  # dashed red box: a note nobody read
            d.line((k, y0 - 8, min(k + 14, x1 + 8), y0 - 8), fill=(185, 28, 28), width=6)
            d.line((k, y1 + 8, min(k + 14, x1 + 8), y1 + 8), fill=(185, 28, 28), width=6)
        for k in range(y0 - 8, y1 + 8, 28):
            d.line((x0 - 8, k, x0 - 8, min(k + 14, y1 + 8)), fill=(185, 28, 28), width=6)
            d.line((x1 + 8, k, x1 + 8, min(k + 14, y1 + 8)), fill=(185, 28, 28), width=6)
        d.rectangle((x0 - 8, y1 - 30, x0 + 176, y1 + 8), fill=(185, 28, 28))
        d.text((x0 + 2, y1 - 27), "NOT READ", font=_font(22), fill="white")
    img.save(out, quality=88)
    return out


def write_reports(res: BoardResult, photo: str | Path, meeting, out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    tickets = out / "action_items.csv"
    with tickets.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["item_id", "summary", "assignee", "assignee_email", "due_date", "status", "question", "notes"])
        for a in res.actions:
            w.writerow([a.item_id, a.summary, a.owner.name if a.owner else "", a.owner.email if a.owner else "",
                        a.due.isoformat() if a.due else "", a.status, ask(a), " | ".join(a.notes)])
    ready = [a for a in res.actions if a.status == READY]
    body = [f"# Retro {meeting:%d %b %Y} · {len(res.actions)} actions, {len(ready)} ready", ""]
    if res.unread:
        body += [f"> ⚠️ {len(res.unread)} note(s) on the board were not read (marked NOT READ on the photo, in "
                 f"{', '.join(sorted({c for c, _ in res.unread}))}). Please read them out before you close this.", ""]
    body += ["![Annotated board](board_annotated.jpg)", "", "## Actions", "",
             "| # | Action | Owner | Due | Status |", "|---|---|---|---|---|"]
    for a in res.actions:
        owner = a.owner.name if a.owner else (" / ".join(p.name for p in a.candidates) + "?" if a.candidates else "—")
        due = f"{a.due:%a %d %b}" if a.due else "—"
        body.append(f"| {a.item_id} | {a.summary} | {owner} | {due} | {a.status.replace('_', ' ').lower()} |")
    open_q = [a for a in res.actions if a.status != READY]
    if open_q:
        body += ["", "## Questions for the team", ""]
        body += [f"- **{a.item_id} {a.summary}:** {ask(a)} ({'; '.join(a.notes)})" for a in open_q]
    notes_ready = [a for a in ready if a.notes]
    if notes_ready:
        body += ["", "## Dates adjusted", ""] + [f"- {a.item_id}: {'; '.join(a.notes)}" for a in notes_ready]
    for col in [c for c in res.coverage if c != "Actions"]:
        items = [n.text for n in res.reading.notes if n.column == col]
        body += ["", f"## {col}", ""] + [f"- {t}" for t in items]
    summary = out / "retro_summary.md"
    summary.write_text("\n".join(body) + "\n")
    board = annotate(res, Path(photo), out / "board_annotated.jpg")
    return {"tickets": tickets, "summary": summary, "board": board}
