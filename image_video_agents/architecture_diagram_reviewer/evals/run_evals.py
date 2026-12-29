"""Scenario eval: harder architecture graphs, in two sets.

The model's job is to transcribe a diagram into nodes, zones and labelled arrows; the risk rules then run in
code. Each case here is such a transcription: the clean reviewed design from the samples with one change made
to it, so exactly one risk (or none) should appear.

- dev: cases used while improving the rules.
- held_out: written and committed together with the dev set, before any tuning, and never used to tune.

    python evals/run_evals.py            # both sets; writes evals/results.md
Exit code 1 if either set drops below the floor in this file.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arch_agent.review import review  # noqa: E402
from arch_agent.schemas import Diagram  # noqa: E402

PASS_FLOOR = {"dev": 0.70, "held_out": 0.50}
CLEAN = json.loads((ROOT / "samples" / "mock_diagrams.json").read_text())["loan_assistant_B.png"]


def variant(fn=None):
    d = copy.deepcopy(CLEAN)
    if fn:
        fn(d)
    return d


def node(d, nid):
    return next(n for n in d["nodes"] if n["id"] == nid)


def add_node(d, nid, label, typ, zone="Private VPC", replicas=2, pii=False):
    d["nodes"].append({"id": nid, "label": label, "type": typ, "zone": zone, "replicas": replicas, "holds_pii": pii})


def edge(d, s, t, label):
    d["edges"].append({"source": s, "target": t, "label": label})


def relabel(d, s, t, label):
    next(e for e in d["edges"] if e["source"] == s and e["target"] == t)["label"] = label


def bypass(d): edge(d, "n1", "n5", "HTTPS")
def second_service(d):
    add_node(d, "n11", "Summary worker", "service", replicas=2)
    edge(d, "n11", "n6", "SQL/TLS")
    edge(d, "n11", "n8", "prompt")
def plain_http(d): relabel(d, "n2", "n4", "http")
def jdbc(d): relabel(d, "n5", "n6", "JDBC")
def no_monitoring(d):
    d["nodes"] = [n for n in d["nodes"] if n["type"] != "monitoring"]
    d["edges"] = [e for e in d["edges"] if e["target"] != "n9"]
def lb_single(d): node(d, "n4")["replicas"] = 1
def public_bucket(d):
    add_node(d, "n12", "Public assets bucket", "storage", zone="Public", replicas=2)
    edge(d, "n2", "n12", "S3 API")
def http2_tls(d): relabel(d, "n2", "n4", "HTTP/2 over TLS")
def via_queue(d):
    add_node(d, "n13", "Jobs queue", "queue")
    add_node(d, "n14", "LLM worker", "service")
    edge(d, "n5", "n13", "loan file")
    edge(d, "n13", "n14", "job")
    edge(d, "n14", "n8", "prompt")
def public_cache(d):
    add_node(d, "n15", "Session cache", "cache", zone="Public")
    edge(d, "n2", "n15", "TLS")
def direct_too(d): edge(d, "n5", "n8", "prompt")
def db_single(d): node(d, "n6")["replicas"] = 1
def mtls(d): relabel(d, "n5", "n6", "mTLS")
def lower_zone(d):
    for n in d["nodes"]:
        if n["zone"] == "Public":
            n["zone"] = "public"
def partner(d):
    add_node(d, "n16", "Partner bank API", "external", zone="Public", replicas=1)
    edge(d, "n16", "n5", "HTTPS")


CASES = {
    "dev": {
        "D01": ("the reviewed design, unchanged", variant(), set()),
        "D02": ("app calls the loan API around the gateway", variant(bypass), {"AUTH_BYPASS"}),
        "D03": ("a second service reads customer data and calls the LLM directly", variant(second_service), {"PII_TO_LLM_NO_GUARDRAIL"}),
        "D04": ("gateway to load balancer over plain http", variant(plain_http), {"UNENCRYPTED_HOP"}),
        "D05": ("customer DB connection labelled JDBC only", variant(jdbc), {"DB_TLS_NOT_SHOWN"}),
        "D06": ("monitoring removed", variant(no_monitoring), {"NO_MONITORING"}),
        "D07": ("one load balancer", variant(lb_single), {"SINGLE_POINT_OF_FAILURE"}),
        "D08": ("gateway writes to a bucket in the public zone", variant(public_bucket), {"PUBLIC_TO_DATASTORE"}),
    },
    "held_out": {
        "H01": ("'HTTP/2 over TLS' across zones", variant(http2_tls), set()),
        "H02": ("customer data reaches the LLM through a queue and a worker", variant(via_queue), {"PII_TO_LLM_NO_GUARDRAIL"}),
        "H03": ("session cache in the public zone", variant(public_cache), {"PUBLIC_TO_DATASTORE"}),
        "H04": ("guardrail present, but also a direct call to the LLM", variant(direct_too), {"PII_TO_LLM_NO_GUARDRAIL"}),
        "H05": ("customer DB with one instance", variant(db_single), {"SINGLE_POINT_OF_FAILURE"}),
        "H06": ("customer DB connection labelled mTLS", variant(mtls), set()),
        "H07": ("zone written in lower case", variant(lower_zone), set()),
        "H08": ("partner API calls the loan API around the gateway", variant(partner), {"AUTH_BYPASS"}),
    },
}


def main(sets=("dev", "held_out")) -> int:
    table, fails = {}, False
    for s in sets:
        rows = []
        for name, (why, d, want) in CASES[s].items():
            got = {r.code for r in review(Diagram.model_validate(d))}
            problems = []
            if want - got:
                problems.append("missed " + ", ".join(sorted(want - got)))
            if got - want:
                problems.append("extra " + ", ".join(sorted(got - want)))
            shown = ", ".join(sorted(got)) or "no risks"
            rows.append((name, why, shown, "; ".join(problems), not problems))
            print(f"{'PASS' if not problems else 'FAIL'}  {s:<8} {name}  {why}  [{shown}]  {'; '.join(problems)}")
        table[s] = rows
        fails |= sum(r[4] for r in rows) / len(rows) < PASS_FLOOR[s]
    lines = ["# Architecture diagram reviewer scenario eval", ""]
    for s, rows in table.items():
        p = sum(r[4] for r in rows)
        lines.append(f"**{s.replace('_', '-')}: {p}/{len(rows)} ({p / len(rows):.0%})**  ")
    lines += ["", "Pass means exactly the expected risks are raised for the changed design, nothing missed and nothing "
              "extra. The held-out set was written and committed with the dev set before any tuning and is never used "
              "to tune.", ""]
    for s, rows in table.items():
        lines += [f"## {s.replace('_', '-')}", "", "| Case | Scenario | Risks | Problems | |", "|---|---|---|---|---|"]
        lines += [f"| {a} | {b} | {c} | {d or '-'} | {'✅' if ok else '❌'} |" for a, b, c, d, ok in rows]
        lines.append("")
    (ROOT / "evals" / "results.md").write_text("\n".join(lines))
    for s, rows in table.items():
        p = sum(r[4] for r in rows)
        print(f"{s}: {p}/{len(rows)} ({p / len(rows):.0%})")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
