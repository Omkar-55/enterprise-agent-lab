"""Write a self-contained HTML report: one summary strip and a card per call."""

from __future__ import annotations

import html


def _bar(v: float) -> str:
    colour = "#4cc38a" if v >= 0.8 else "#f5b84a" if v >= 0.5 else "#ef6461"
    return f'<div class="bar"><span style="width:{v*100:.0f}%;background:{colour}"></span></div>'


def render(results: list[dict], summary: dict, rubric: dict) -> str:
    e = html.escape
    items_rows = "".join(f"<tr><td>{e(k)}</td><td>{v:.0%}</td><td>{_bar(v)}</td></tr>" for k, v in summary["item_pass_rates"].items())
    cards = []
    for r in sorted(results, key=lambda x: x["score"]):
        status = "critical" if r["critical_fail"] else "pass" if r["passed"] else "fail"
        rows = "".join(
            f"<tr class='{'ok' if it['passed'] else 'bad'}'><td>{e(it['id'])}{' ⚑' if it['critical'] else ''}</td>"
            f"<td>{it['points']}/{it['weight']}</td><td>{e(str(it.get('evidence') or ''))[:160]}</td></tr>"
            for it in r["items"])
        tips = "".join(f"<li>{e(t)}</li>" for t in r["coaching"]) or "<li>Nothing to coach.</li>"
        cards.append(f"""<div class="card {status}"><div class="head"><b>{e(r['call_id'])}</b>
<span class="muted">{e(r['channel'])} · judge: {e(r['judge'])}</span><span class="score">{r['score']:.0f}</span></div>
<table>{rows}</table><div class="muted">Coaching</div><ul>{tips}</ul></div>""")
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Call QA report</title><style>
body{{font:14px/1.45 system-ui,sans-serif;background:#0f1115;color:#e8eaf0;margin:0;padding:20px}}
h1{{font-size:18px}} .muted{{color:#9aa3b2;font-size:12px}} .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:14px}}
.kpis{{display:flex;gap:14px;flex-wrap:wrap;margin:12px 0}} .kpi{{background:#171a21;border:1px solid #2a2f3a;border-radius:10px;padding:10px 14px}}
.kpi b{{font-size:22px;display:block}} table{{width:100%;border-collapse:collapse;font-size:13px}} td{{padding:4px 6px;border-bottom:1px solid #2a2f3a;vertical-align:top}}
.card{{background:#171a21;border:1px solid #2a2f3a;border-left:4px solid #4cc38a;border-radius:10px;padding:12px}}
.card.fail{{border-left-color:#f5b84a}} .card.critical{{border-left-color:#ef6461}}
.head{{display:flex;gap:10px;align-items:baseline;margin-bottom:6px}} .score{{margin-left:auto;font-size:22px;font-weight:600}}
tr.bad td:first-child{{color:#ef6461}} .bar{{background:#2a2f3a;border-radius:4px;height:8px;width:160px}} .bar span{{display:block;height:8px;border-radius:4px}}
</style></head><body><h1>Call QA report · {e(rubric['name'])}</h1>
<div class="kpis"><div class="kpi"><b>{summary['calls']}</b><span class="muted">calls</span></div>
<div class="kpi"><b>{summary['avg_score']}</b><span class="muted">average score</span></div>
<div class="kpi"><b>{summary['pass_rate']:.0%}</b><span class="muted">pass (≥{rubric['pass_mark']})</span></div>
<div class="kpi"><b>{summary['critical_fail_rate']:.0%}</b><span class="muted">critical compliance fails</span></div></div>
<h2 class="muted">Pass rate by rubric item</h2><table style="max-width:520px">{items_rows}</table>
<h2 class="muted">Calls, worst first (⚑ = critical item)</h2><div class="grid">{''.join(cards)}</div></body></html>"""
