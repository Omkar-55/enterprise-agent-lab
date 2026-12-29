---
name: prd-launch-brief
description: Writes and reviews product requirements documents (PRDs) for AI features, and turns an approved PRD into a one-page launch brief for sales and support. Uses a template with success metrics (baseline and target), an AI evaluation plan, guardrails and a staged rollout with a kill switch, then runs a lint script that scores the draft and lists what a reviewer would send back. Use when a user asks to write, draft, review, critique or tighten a PRD, product spec, feature brief, one-pager or launch plan, especially for an AI, LLM or agent feature. For building the eval test cases themselves, use eval-case-writer. For deciding which actions an AI agent may take without approval, use agent-autonomy-policy; for comparing building with buying an AI feature, use ai-build-buy-wait.
license: MIT
compatibility: Needs Python 3.9+ (standard library only) for the lint script.
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: product-management
---

# PRD and launch brief

A PRD is ready for review when a skeptical reviewer cannot find an obvious gap.
This skill drafts in a fixed shape and then checks the draft with
`scripts/prd_lint.py`, so the gaps are found before the review, not in it.

## Mode 1: write a PRD

1. **Collect the inputs** the user has: the problem, who has it, any numbers
   (volumes, costs, current rates), constraints and deadlines. Ask at most three
   questions, and only for facts you cannot leave as a marked assumption.
2. **Draft from** [assets/prd_template.md](assets/prd_template.md). Keep every
   section. Where you lack a fact, write your best estimate and add it to
   *Open questions* with who should confirm it. Do not leave `TBD` or `<...>`.
3. **For the AI parts**, read
   [references/ai_feature_checklist.md](references/ai_feature_checklist.md) and
   answer each point that applies in the *AI design*, *Evaluation plan* and
   *Guardrails* sections.
4. **Lint it:**
   ```bash
   python3 scripts/prd_lint.py draft.md --format md
   ```
   Fix every high issue. Fix medium issues unless the user said to skip them.
   Re-run until the score is 85 or more, then share the draft and the final
   score. Say which numbers are your estimates.

## Mode 2: review someone's PRD

1. Run the lint script on their file first and keep its table.
2. Then read it as a reviewer would. The script checks structure; you check
   substance:
   - Is the problem real and sized, or is it "competitors have one"?
   - Do the metrics measure the goal, or just activity?
   - Could the pass bar be met by a bad product (for example, accuracy on easy
     cases only)?
   - Is any AI action with side effects (money, messages, data changes) gated by
     a person?
3. Reply with the score, the top three changes in priority order, and the full
   lint table. Do not rewrite their document unless asked.

## Mode 3: launch brief

When the PRD is approved, fill
[assets/launch_brief_template.md](assets/launch_brief_template.md) from it for
sales and support. Use customer words, not internal names. Put limitations in
the brief before customers find them, and copy the kill-switch owner from the
PRD.

## Rules

- Never invent evidence. A number you estimated is labelled as an estimate.
- Keep company-confidential details (unreleased plans, customer names) out of
  anything the user says will go outside the company.
- The lint score measures completeness, not whether the idea is good. Say so if
  the user treats it as approval.

## Examples

| File | Lint score | Why |
|---|---|---|
| `examples/good_prd.md` | 100 | AI dispute copilot for a payments platform: sized problem, metrics table with a guardrail, 400-case eval with a pass bar, staged rollout and a kill switch |
| `examples/weak_prd.md` | 30 | "We need a chatbot": no users, no eval, no guardrails, targets TBD, launch to everyone at once |
