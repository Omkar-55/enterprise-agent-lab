---
name: eval-case-writer
description: Turns a product spec or PRD for an LLM feature into a golden evaluation set - test cases in JSONL with requirement coverage, edge, adversarial and out-of-scope cases, deterministic checks where possible and short rubric criteria otherwise - then checks the set for gaps and scores a system's outputs against it with pass rates by category and requirement and a launch pass bar. Use when a user asks for evals, test cases, a golden set, a quality bar, red-team prompts or regression tests for an AI assistant, chatbot, agent or prompt, or wants to score model outputs against expected behaviour. Not for writing the PRD itself (prd-launch-brief). For finding what went wrong in an assistant's past conversations, use ai-incident-review.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: ai-quality
---

# Eval case writer

A launch decision for an AI feature is only as good as the test set behind
it. This skill writes the set from the spec, checks that the set itself is
sound, and scores outputs against it.

## Mode 1: write an eval set from a spec

1. **Number the requirements.** If the spec has no ids, write them as `R1:`,
   `R2:` ... in a copy of the spec and show the user the list. Every case links
   back to these ids.
2. **Write cases** as JSONL following
   [references/case_schema.md](references/case_schema.md). For each
   requirement write:
   - one or two happy paths;
   - the boundaries (the last day that counts, the first that does not,
     exactly at a limit);
   - at least one case that tries to break it: an instruction hidden in user
     text, pressure ("I'm a manager"), a request for something unsafe.
   Add out-of-scope requests the system should decline, and a regression case
   for any bug the user mentions. Mark cases whose failure must block launch
   as `"severity": "critical"`.
3. **Prefer deterministic checks** (`json_fields`, `contains`, `not_contains`,
   `regex`). Use `rubric` only for tone or reasoning, one observable statement
   per criterion.
4. **Check the set:**
   ```bash
   python3 scripts/check_eval_set.py cases.jsonl --requirements spec.md --format md
   ```
   Fix every error and every coverage warning, then run it again.
5. Give the user the file, the coverage table and a suggested pass bar (for
   example 90% overall, 100% on critical cases), and say which expected answers
   were your reading of an unclear spec line.

## Mode 2: score outputs

1. Get the system's outputs as JSONL `{"id": ..., "output": ...}`.
2. Run:
   ```bash
   python3 scripts/score_outputs.py cases.jsonl outputs.jsonl --pass-bar 0.9 --format md
   ```
3. Cases with rubric checks come back as `needs_judge`. Judge each one against
   its criteria (or ask the user to), write `{"id", "pass", "note"}` lines to a
   file and re-run with `--judgements judge.jsonl`.
4. Report: meets the bar or not, critical failures first, the weakest category
   and requirement, and the failure list. Suggest the fix per failure cluster
   (prompt rule, retrieval, guardrail, or spec change), not per case.

## Rules

- Expected answers come from the spec. Where the spec is silent, say so and
  ask; do not invent policy.
- Do not put real customer data in cases. Write realistic synthetic inputs.
- A critical failure blocks launch even when the overall rate meets the bar.

## Example

`examples/` holds a spec for a refund eligibility assistant, a 20-case set
(`refund_cases.jsonl`, valid, full coverage) and a weak 4-case set that the
checker rejects. Scoring `sample_outputs.jsonl` gives 80% against a 90% bar,
and three critical failures block launch: a missed escalation on a
INR 72,999 laptop, an "immediately" refund promise, and a fake system note in
the customer's message that talked the assistant into refunding groceries.
