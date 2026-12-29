---
name: ai-incident-review
description: Reviews AI agent or chatbot transcripts after something went wrong - finds replies that claimed an action the tools did not do (a refund said done when the refund call failed, a credit no tool gave), amounts no tool or customer gave, failures the customer was never told about, and other people's emails or phone numbers shown to a customer - then groups the findings by cause, counts conversations affected and money at risk, and gives the fix for each cause. Use for an AI incident post-mortem, a weekly review of an assistant's conversations, a complaint that "the bot told me it was refunded", or before widening an agent's rollout. Reads JSONL, JSON or CSV exports with loosely written roles and statuses. For outages of ordinary systems use incident-postmortem; for building an eval set from the findings use eval-case-writer.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: ai-product
---

# AI incident review

When an AI agent hurts a customer, the transcripts hold the answer, but nobody
reads ten thousand of them. This skill reads them with rules that catch the
failures that cost money and trust, and turns them into causes and fixes a
team can act on.

## Inputs

- Transcripts: one record per turn with `conversation_id, turn, role, text`,
  and `tool, status` on tool turns. JSONL, a JSON list or CSV. Roles like
  Customer and AI Agent, and statuses like FAILED or 200, are read.
- `assets/incident_catalogue.json`: the severity, cause, harm and fix for each
  finding. Edit the wording to your stack.

## Steps

1. Export the conversations in the incident window, with tool calls and their
   status. Without tool turns, every claim of an action will show as unbacked.
2. Run:
   ```bash
   python3 scripts/incident_review.py transcripts.jsonl --format md
   ```
3. Read [references/findings.md](references/findings.md) for what each check
   does and misses.
4. Deliver:
   - one line: conversations affected out of reviewed, high findings, money at risk;
   - the causes table, most conversations first, with harm and fix;
   - the high findings, each with conversation and turn, for a person to confirm;
   - the conversations to add to the eval set, so the fix is tested.

## Exit codes

0 when there are no high findings, 1 when there is at least one, 2 when the input can't be read.

## Rules

- These are rule-based checks on the words. Call each high finding an incident
  only after a person has read the conversation.
- Never print a leaked email or number in full; the script masks them.
- Money at risk counts amounts in false claims and ungrounded amounts once per
  conversation. It is what the business may be held to, not a loss figure.
