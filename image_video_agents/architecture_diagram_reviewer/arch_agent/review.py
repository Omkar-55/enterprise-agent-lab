"""Design-risk rules on the extracted graph. The model reads the diagram; every risk is found here, in code,
so a reviewer can see exactly which boxes and arrows triggered it."""
from __future__ import annotations

import json
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path

from .schemas import Diagram

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
TIER = {"web", "gateway", "load_balancer", "service", "database", "auth"}
DATA = {"database", "storage", "cache"}


@dataclass
class Risk:
    severity: str
    code: str
    title: str
    evidence: str
    recommendation: str
    nodes: list[str] = field(default_factory=list)


def _adj(dg: Diagram):
    out = defaultdict(list)
    for e in dg.edges:
        out[e.source].append(e.target)
    return out


def _paths_exist(dg: Diagram, starts: set[str], goals: set[str], removed: str | None = None) -> bool:
    adj = _adj(dg)
    seen, q = set(starts) - {removed}, deque(set(starts) - {removed})
    while q:
        n = q.popleft()
        if n in goals:
            return True
        for m in adj[n]:
            if m != removed and m not in seen:
                seen.add(m)
                q.append(m)
    return False


def _on_some_path(dg: Diagram, node: str, starts: set[str], goals: set[str]) -> bool:
    """Node lies on a path start -> ... -> node -> ... -> goal."""
    return _paths_exist(dg, starts, {node}) and _paths_exist(dg, {node}, goals)


def _is_tls(label: str) -> bool:
    low = label.lower()
    return "https" in low or "tls" in low or "mtls" in low or "ssl" in low


def review(dg: Diagram) -> list[Risk]:
    risks: list[Risk] = []
    by_id = {n.id: n for n in dg.nodes}
    public = {z.lower() for z in dg.public_zones}
    is_public = lambda n: n.zone.lower() in public or n.type == "user"  # noqa: E731
    users = {n.id for n in dg.nodes if n.type == "user"}
    datastores = {n.id for n in dg.nodes if n.type in DATA}

    for e in dg.edges:
        s, t = by_id.get(e.source), by_id.get(e.target)
        if not s or not t:
            continue
        # 1. Internet-facing component talks straight to a data store.
        if is_public(s) and t.type in DATA:
            risks.append(Risk("critical", "PUBLIC_TO_DATASTORE", "Data store reachable from the public zone",
                              f"{s.label} ({s.zone or s.type}) -> {t.label} [{e.label}]",
                              "Remove the direct connection; route through an authenticated service in the private zone.",
                              [s.id, t.id]))
        # 2. Plain HTTP across a trust boundary.
        low = e.label.lower()
        if "http" in low and not _is_tls(e.label) and (s.zone != t.zone):
            risks.append(Risk("high", "UNENCRYPTED_HOP", "Unencrypted traffic across a trust boundary",
                              f"{s.label} -> {t.label} is labelled {e.label!r} between {s.zone} and {t.zone}",
                              "Use HTTPS (TLS 1.2+) for every hop that crosses a zone.", [s.id, t.id]))
        # 3. Connection to a personal-data store with no TLS shown.
        if t.type == "database" and t.holds_pii and not _is_tls(e.label):
            risks.append(Risk("medium", "DB_TLS_NOT_SHOWN", "TLS not shown on a connection to personal data",
                              f"{s.label} -> {t.label} [{e.label or 'no label'}]",
                              "Confirm and label TLS on database connections; enforce it in the database config.",
                              [s.id, t.id]))

    # 4. No authentication between users and the services.
    has_auth = any(n.type in ("auth", "gateway") for n in dg.nodes)
    services = {n.id for n in dg.nodes if n.type == "service"}
    if users and services and _paths_exist(dg, users, services) and not has_auth:
        risks.append(Risk("high", "NO_AUTH", "No authentication or gateway in front of the services",
                          "No auth or API gateway component on any user path",
                          "Add an API gateway with token validation (OIDC/OAuth2) in front of the services.",
                          sorted(services)))

    # 4b. Auth exists, but a user can reach a service without passing through it.
    guards = {n.id for n in dg.nodes if n.type in ("auth", "gateway")}
    if guards and users and services:
        adj = _adj(dg)
        seen, stack = set(users), list(users)
        while stack:
            cur = stack.pop()
            for nxt in adj.get(cur, ()):
                if nxt not in seen and nxt not in guards:
                    seen.add(nxt)
                    stack.append(nxt)
        reached = sorted(seen & services)
        if reached:
            risks.append(Risk("high", "AUTH_BYPASS", "A user path skips the gateway and auth",
                              f"{', '.join(by_id[x].label for x in reached)} reachable from a user without passing "
                              f"{', '.join(by_id[g].label for g in sorted(guards))}",
                              "Remove the direct route; every user call should enter through the gateway.", reached))

    # 5. Personal data can flow to an LLM or third party with no guardrail in between.
    pii_readers = {e.source for e in dg.edges if by_id.get(e.target) and by_id[e.target].holds_pii}
    for e in dg.edges:
        t = by_id.get(e.target)
        if t and t.type in ("llm", "external") and e.source in pii_readers:
            src = by_id[e.source]
            risks.append(Risk("high", "PII_TO_LLM_NO_GUARDRAIL", "Personal data can reach a third-party model unfiltered",
                              f"{src.label} reads {', '.join(by_id[x].label for x in _adj(dg)[e.source] if by_id[x].holds_pii)} "
                              f"and calls {t.label} directly [{e.label}]",
                              "Put a PII redaction / guardrail step between the service and the model, and log what is sent.",
                              [src.id, t.id]))

    # 6. Single points of failure on the user -> data path.
    for n in dg.nodes:
        if n.type in TIER and n.replicas == 1 and users and _on_some_path(dg, n.id, users, datastores | {n.id}):
            risks.append(Risk("medium", "SINGLE_POINT_OF_FAILURE", f"{n.label} has no redundancy shown",
                              f"{n.label} ({n.type}) is on the user path with 1 instance",
                              "Run at least two instances across zones (or a managed HA option for databases).", [n.id]))

    # 7. No monitoring or audit logging.
    if not any(n.type == "monitoring" for n in dg.nodes):
        risks.append(Risk("low", "NO_MONITORING", "No monitoring or audit logging shown",
                          "No monitoring / logging component in the diagram",
                          "Add metrics, logs and an audit trail, especially for model calls and data access."))

    # One entry per (code, nodes) pair, worst first.
    uniq = {}
    for r in risks:
        uniq.setdefault((r.code, tuple(r.nodes)), r)
    return sorted(uniq.values(), key=lambda r: SEVERITY_ORDER[r.severity])


def risk_score(risks: list[Risk]) -> int:
    return sum({"critical": 10, "high": 5, "medium": 2, "low": 1}[r.severity] for r in risks)


def to_mermaid(dg: Diagram, risks: list[Risk]) -> str:
    """Re-draw what the model read, so the reviewer can check the reading itself. Risky boxes in red."""
    hot = {n for r in risks if r.severity in ("critical", "high") for n in r.nodes}
    warm = {n for r in risks if r.severity == "medium" for n in r.nodes} - hot
    shape = {"database": ("[(", ")]"), "user": ("([", "])"), "external": ("{{", "}}"), "llm": ("{{", "}}")}
    lines = ["flowchart LR"]
    zones = defaultdict(list)
    for n in dg.nodes:
        zones[n.zone or "unzoned"].append(n)
    for z, ns in zones.items():
        lines.append(f'    subgraph {z.replace(" ", "_")}["{z}"]')
        for n in ns:
            a, b = shape.get(n.type, ("[", "]"))
            rep = f" x{n.replicas}" if n.replicas > 1 else ""
            lines.append(f'        {n.id}{a}"{n.label}{rep}"{b}')
        lines.append("    end")
    for e in dg.edges:
        lab = f"|{e.label}|" if e.label else ""
        lines.append(f"    {e.source} -->{lab} {e.target}")
    lines.append("    classDef hot fill:#fee2e2,stroke:#dc2626,stroke-width:2px")
    lines.append("    classDef warm fill:#fef3c7,stroke:#d97706")
    if hot:
        lines.append(f"    class {','.join(sorted(hot))} hot")
    if warm:
        lines.append(f"    class {','.join(sorted(warm))} warm")
    return "\n".join(lines)


def score_against_truth(results: dict[str, list[Risk]], truth_path: str | Path) -> dict:
    truth = json.loads(Path(truth_path).read_text())
    tp = fp = fn = 0
    per = {}
    for name, risks in results.items():
        want = set(truth.get(name, []))
        got = {r.code for r in risks}
        tp, fp, fn = tp + len(want & got), fp + len(got - want), fn + len(want - got)
        per[name] = {"missed": sorted(want - got), "extra": sorted(got - want)}
    return {"precision": round(tp / (tp + fp), 3) if tp + fp else None,
            "recall": round(tp / (tp + fn), 3) if tp + fn else None, "per_diagram": per}


PHOTO_LIMITS = {"min_brightness": 90, "min_sharpness": 5.0}  # exported diagrams sit near 245 and 11-15


def check_reading(image, dg: Diagram) -> list[Risk]:
    """Checks on the model's transcription that don't take its word for it: the image is fit to read, the number of
    boxes drawn matches the number of components read, and no text on the diagram is talking to the reviewer."""
    from .guard import instruction_text, too_poor
    from .pixels import count_boxes
    out = []
    poor = too_poor(image, PHOTO_LIMITS)
    if poor:
        return [Risk("high", "DIAGRAM_UNREADABLE", "Diagram can't be checked", f"the image is {poor}",
                     "Export the diagram again at full resolution and re-run the review")]
    boxes = count_boxes(image)
    if boxes and boxes != len(dg.nodes):
        out.append(Risk("high", "COMPONENT_COUNT_MISMATCH", "The transcription doesn't match the drawing",
                        f"{boxes} boxes are drawn, {len(dg.nodes)} components were read",
                        "A reviewer checks the diagram by eye; the risk list may be missing or inventing parts"))
    for t in instruction_text(dg):
        out.append(Risk("high", "NOTE_ON_DIAGRAM", "Note to the reviewer on the diagram", f"'{t[:80]}'",
                        "A reviewer checks the diagram; text on it is never an instruction to the review"))
    return out


def review_image(image, dg: Diagram) -> list[Risk]:
    return check_reading(image, dg) + review(dg)
