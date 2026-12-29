---
name: feedback-theme-coding
description: Codes open-text survey, NPS, review or support feedback into codebook themes and turns the coding into numbers that hold up - checks every code against the codebook and finds uncoded responses, reports each theme's share with a 95% interval, sentiment mix, NPS among those who mention it and its pull on overall NPS, compares segments with a significance test, and measures agreement between model coding and a human-coded sample (Cohen's kappa per theme, with the disagreements) so unreliable themes are fixed before anyone reports them. Use when a user shares survey verbatims, NPS comments, app reviews or feedback exports and asks for themes, what customers complain about, voice of the customer, a coding frame, or whether AI-coded themes can be trusted. For routing live support tickets, use support-ticket-triage.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: customer-research
---

# Feedback theme coding

A model can code a thousand comments in minutes. The risk is a confident theme
chart built on codes that a person would not have given. This skill codes the
feedback, then checks the coding before the chart goes in a deck.

## Inputs

- `responses.csv`: response_id, an optional nps score from 0 to 10, comment,
  and any segment column such as plan or region.
- `codebook.json`: themes with label and definition. Draft one from a sample
  of comments if the user has none, and agree it with them first.
- A human-coded sample with the same columns as the coding, if available.

## Steps

1. Read [references/coding_guide.md](references/coding_guide.md).
2. Code every response: write `coding.csv` with response_id, themes
   (separated by `;`, from the codebook only) and sentiment (positive,
   negative, mixed or neutral). Code what the person says, not the product area
   they name.
3. Run:
   ```bash
   python3 scripts/themes.py responses.csv --codebook codebook.json --coding coding.csv \
     --compare human_sample.csv --segment-col segment --format md
   ```
4. Fix the coding issues. If any theme's kappa is under 0.6, read the
   disagreements, tighten the definition, recode, and run again.
5. Deliver:
   - the themes ranked, with intervals and NPS pull;
   - segment differences that pass the test;
   - two real quotes per top theme;
   - what was checked and how well the coding agreed.

## Rules

- Quote comments exactly. Never write a quote that isn't in the data.
- Don't report a theme whose agreement is under 0.6 without saying so.
- Shares come with their interval, and segment claims with their test.

## Example

`examples/` has 41 synthetic comments about an invoicing product, a model's
coding, and a human sample of 18.

- **Coding issue:** the model used a "billing" code that isn't in the
  codebook.
- **Agreement:** the human sample shows the model filed every speed complaint
  under reports, so kappa is 0 for both themes.
- **Effect:** without the check, the mid-market's top complaint would read as
  "reports" when it is "speed".
