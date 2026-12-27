"""Render the reviewed SOP as Markdown (for Git/Confluence) and a single-file HTML (for sharing)."""
from __future__ import annotations

import base64
import html
from pathlib import Path

from .checks import QualityReport
from .schemas import SOPDraft


def render_markdown(draft: SOPDraft, shots: dict[int, Path], report: QualityReport,
                    run_info: dict, out_dir: Path) -> Path:
    lines: list[str] = []
    status = "NEEDS REVIEW" if report.needs_review else "READY TO PUBLISH"
    lines += [f"# {draft.title}", "",
              f"> **Status: {status}** · quality score {report.score}/100 · "
              f"generated from `{run_info['video']}` by `{run_info['model']}`", "",
              draft.process_summary, ""]
    if draft.application:
        lines += [f"**Application:** {draft.application}  "]
    if draft.roles:
        lines += [f"**Who does this:** {', '.join(draft.roles)}  "]
    if draft.prerequisites:
        lines += ["", "## Before you start", *[f"- {p}" for p in draft.prerequisites]]
    lines += ["", "## Steps", ""]
    for n, s in enumerate(draft.steps, 1):
        flag = " 🔒 *screenshot redacted*" if s.sensitive_data else ""
        lines.append(f"### {n}. {s.action}  `{s.timestamp}`{flag}")
        if s.ui_element:
            lines.append(f"- **Where:** {s.ui_element}")
        if s.input_value:
            lines.append(f"- **Enter:** `{s.input_value}`")
        if s.expected_result:
            lines.append(f"- **You should see:** {s.expected_result}")
        if n in shots:
            lines.append(f"\n![Step {n}]({shots[n].relative_to(out_dir).as_posix()})")
        lines.append("")
    if draft.open_questions:
        lines += ["## Open questions for the process owner", *[f"- [ ] {q}" for q in draft.open_questions], ""]
    if report.findings:
        lines += ["## Quality checks", "", "| Severity | Check | Step | Detail |", "|---|---|---|---|"]
        for f in report.findings:
            lines.append(f"| {f.severity} | {f.code} | {f.step or ''} | {f.message} |")
        lines.append("")
    cost = run_info.get("cost_usd")
    lines += ["---",
              f"<sub>Tokens in/out: {run_info['input_tokens']:,}/{run_info['output_tokens']:,}"
              + (f" · est. cost ${cost:.4f}" if cost is not None else "")
              + f" · {run_info['latency_s']:.1f}s</sub>"]
    path = out_dir / "SOP.md"
    path.write_text("\n".join(lines))
    return path


def render_html(draft: SOPDraft, shots: dict[int, Path], report: QualityReport,
                run_info: dict, out_dir: Path) -> Path:
    e = html.escape
    status = "Needs review" if report.needs_review else "Ready to publish"
    color = "#b45309" if report.needs_review else "#15803d"
    parts = [f"""<!doctype html><html><head><meta charset="utf-8"><title>{e(draft.title)}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;color:#1f2937}}
.badge{{display:inline-block;padding:.2rem .6rem;border-radius:999px;color:#fff;background:{color};font-size:.85rem}}
.step{{border:1px solid #e5e7eb;border-radius:10px;padding:1rem;margin:1rem 0}}
.step img{{max-width:100%;border:1px solid #e5e7eb;border-radius:6px;margin-top:.5rem}}
.ts{{font-family:monospace;color:#6b7280}} table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #e5e7eb;padding:.35rem;font-size:.85rem;text-align:left}}</style></head><body>
<h1>{e(draft.title)}</h1><span class="badge">{status} · {report.score}/100</span>
<p>{e(draft.process_summary)}</p>"""]
    for n, s in enumerate(draft.steps, 1):
        img = ""
        if n in shots:
            b64 = base64.b64encode(shots[n].read_bytes()).decode()
            img = f'<img alt="Step {n}" src="data:image/png;base64,{b64}">'
        extra = "".join(
            f"<div><b>{k}:</b> {e(v)}</div>"
            for k, v in (("Where", s.ui_element), ("Enter", s.input_value), ("You should see", s.expected_result)) if v
        )
        lock = " 🔒" if s.sensitive_data else ""
        parts.append(f'<div class="step"><b>{n}. {e(s.action)}</b> <span class="ts">{s.timestamp}</span>{lock}{extra}{img}</div>')
    if draft.open_questions:
        parts.append("<h2>Open questions</h2><ul>" + "".join(f"<li>{e(q)}</li>" for q in draft.open_questions) + "</ul>")
    if report.findings:
        parts.append("<h2>Quality checks</h2><table><tr><th>Severity</th><th>Check</th><th>Step</th><th>Detail</th></tr>"
                     + "".join(f"<tr><td>{f.severity}</td><td>{f.code}</td><td>{f.step or ''}</td><td>{e(f.message)}</td></tr>"
                               for f in report.findings) + "</table>")
    parts.append("</body></html>")
    path = out_dir / "SOP.html"
    path.write_text("\n".join(parts))
    return path
