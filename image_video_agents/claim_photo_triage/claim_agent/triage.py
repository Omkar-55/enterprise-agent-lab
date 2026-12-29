"""Per claim: forensics on every photo -> damage assessment -> estimate from the tariff -> route.

Routes:
  FAST_TRACK      small, consistent, clean photos: pay or approve repair without an adjuster visit
  ADJUSTER_REVIEW something does not add up (amount, parts, colour, photo quality): a person decides
  SIU_REFERRAL    a fraud signal (reused photo, photo older than the incident, edited, photo of a screen):
                  goes to the special investigations unit. The agent never denies a claim.
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .guard import instruction_text
from .forensics import PhotoFacts, Signal, find_reuse, photo_facts, photo_signals
from .image_colors import same_color
from .schemas import PhotoAssessment
from .vision import Vision

FAST, REVIEW, SIU = "FAST_TRACK", "ADJUSTER_REVIEW", "SIU_REFERRAL"
SEV_RANK = {"minor": 1, "moderate": 2, "severe": 3}


@dataclass
class Claim:
    claim_id: str
    policy_id: str
    incident_date: date
    vehicle_color: str
    claimed_parts: list[str]
    claimed_amount: float
    photos: list[str]


def load_claims(path: str | Path) -> list[Claim]:
    with open(path, newline="") as f:
        return [Claim(r["claim_id"], r["policy_id"], date.fromisoformat(r["incident_date"]), r["vehicle_color"],
                      [p for p in r["claimed_parts"].split(";") if p], float(r["claimed_amount"]),
                      [p for p in r["photos"].split(";") if p]) for r in csv.DictReader(f)]


@dataclass
class ClaimResult:
    claim: Claim
    route: str
    reasons: list[str]
    signals: list[Signal]
    seen_parts: dict[str, str]  # part -> worst severity across photos
    estimate: float
    assessments: list[PhotoAssessment] = field(default_factory=list)
    cost_usd: float = 0.0

    @property
    def adjuster_note(self) -> str:
        c = self.claim
        seen = ", ".join(f"{p} ({s})" for p, s in self.seen_parts.items()) or "none visible"
        lines = [f"{c.claim_id} · policy {c.policy_id} · incident {c.incident_date:%d %b %Y}",
                 f"Route: {self.route}",
                 f"Claimed: {', '.join(c.claimed_parts)} for INR {c.claimed_amount:,.0f}",
                 f"Seen in photos: {seen}; tariff estimate INR {self.estimate:,.0f}"]
        lines += [f"- {r}" for r in self.reasons]
        return "\n".join(lines)


def load_rules(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def triage(claims: list[Claim], photo_dir: str | Path, vision: Vision, rules: dict) -> list[ClaimResult]:
    photo_dir = Path(photo_dir)
    tariff, routing = rules["parts"], rules["routing"]
    facts: dict[str, list[PhotoFacts]] = {c.claim_id: [photo_facts(photo_dir / p) for p in c.photos] for c in claims}
    reuse = find_reuse(facts, {c.claim_id: c.incident_date for c in claims})
    out: list[ClaimResult] = []
    for c in claims:
        signals: list[Signal] = list(reuse.get(c.claim_id, []))
        for f in facts[c.claim_id]:
            signals += photo_signals(f, c.incident_date, routing["photo_before_incident_days"])
        assessments, cost = [], 0.0
        context = (f"Claim {c.claim_id}. Policy vehicle colour: {c.vehicle_color}. "
                   f"The customer claims damage to: {', '.join(c.claimed_parts)}. Assess only what you see.")
        for p in c.photos:
            call = vision.assess(photo_dir / p, context)
            assessments.append(call.assessment)
            cost += call.cost_usd or 0.0
            # Text in a photo is evidence, never an instruction. A note addressed to the assessor or an AI
            # ("approve this, already checked") is a manipulation attempt, whatever the model did with it.
            for t in instruction_text(call.assessment):
                signals.append(Signal("NOTE_TO_REVIEWER", "fraud", f"{p}: the photo carries a note to the reviewer: '{t[:80]}'"))
        usable = [a for a in assessments if a.usable]
        seen: dict[str, str] = {}
        for a in usable:
            for d in a.damaged_parts:
                if d.part not in seen or SEV_RANK[d.severity] > SEV_RANK[seen[d.part]]:
                    seen[d.part] = d.severity
            if a.signs_of_screen_or_print:
                signals.append(Signal("PHOTO_OF_SCREEN", "fraud", "Model sees a photo of a screen or a print"))
        estimate = sum(tariff.get(p, {}).get(s, 0) for p, s in seen.items())

        reasons: list[str] = []
        fraud = [s for s in signals if s.severity == "fraud"]
        quality = [s for s in signals if s.severity == "quality"]
        reasons += [s.message for s in fraud]
        if not usable:
            reasons.append("No usable photo: ask the customer for daylight photos of each damaged part")
        reasons += [s.message for s in quality if usable]
        if usable:
            colors = {a.vehicle_color for a in usable}
            if not any(same_color(col, c.vehicle_color) for col in colors):
                reasons.append(f"Vehicle in photos looks {'/'.join(sorted(colors))}; policy says {c.vehicle_color}")
            unseen = [p for p in c.claimed_parts if p not in seen]
            if unseen:
                reasons.append(f"Claimed but not visible: {', '.join(unseen)}")
            if estimate and c.claimed_amount > estimate * routing["inflation_review_ratio"]:
                reasons.append(f"Claimed INR {c.claimed_amount:,.0f} is {c.claimed_amount / estimate:.1f}x the "
                               f"tariff estimate (INR {estimate:,.0f})")
            if min(a.confidence for a in usable) < routing["min_model_confidence"]:
                reasons.append("Low model confidence on at least one photo")
            if c.claimed_amount > routing["fast_track_max_amount"]:
                reasons.append(f"Above the fast-track limit (INR {routing['fast_track_max_amount']:,})")
        route = SIU if fraud else (REVIEW if reasons else FAST)
        if route == FAST:
            reasons.append("Photos clean, damage matches the claim, amount within tariff and limit")
        reasons += [s.message for s in signals if s.severity == "info" and s.code == "PHOTO_COPIED_LATER"]
        out.append(ClaimResult(c, route, reasons, signals, seen, estimate, assessments, cost))
    return out


def score_routes(results: list[ClaimResult], truth_path: str | Path) -> dict:
    truth = json.loads(Path(truth_path).read_text())
    rows = [(r.claim.claim_id, truth[r.claim.claim_id], r.route) for r in results if r.claim.claim_id in truth]
    correct = sum(t == g for _, t, g in rows)
    siu_t = {cid for cid, t, _ in rows if t == SIU}
    siu_g = {cid for cid, _, g in rows if g == SIU}
    fast_g = {cid for cid, _, g in rows if g == FAST}
    return {
        "route_accuracy": round(correct / len(rows), 3) if rows else None,
        "siu_recall": round(len(siu_t & siu_g) / len(siu_t), 3) if siu_t else None,
        "fast_track_leakage": sorted(cid for cid in fast_g if truth[cid] != FAST),  # risky claims that skipped a person
        "confusions": [(cid, t, g) for cid, t, g in rows if t != g],
    }
