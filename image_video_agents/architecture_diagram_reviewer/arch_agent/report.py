"""Design review write-up: risk register, the graph as read (Mermaid, renders on GitHub), and JSON."""
from __future__ import annotations

import json
from pathlib import Path

from .review import Risk, risk_score, to_mermaid
from .schemas import Diagram


def write_review(image: Path, dg: Diagram, risks: list[Risk], run_info: dict, out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = image.stem
    counts = {s: sum(r.severity == s for r in risks) for s in ("critical", "high", "medium", "low")}
    md = [f"# Design review · {dg.title or image.name}", "",
          f"**Risk score {risk_score(risks)}** · {counts['critical']} critical · {counts['high']} high · "
          f"{counts['medium']} medium · {counts['low']} low", "",
          f"Source diagram: `{image.name}`. Check the graph below first: it is what the model read from the image, "
          "and every risk is computed from it.", "",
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
    return {"markdown": md_path, "json": js}
