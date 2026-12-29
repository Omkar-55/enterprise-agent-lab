# Coding open-text feedback

## The codebook

- Write 5 to 12 themes, each with a one-line definition and an example of
  what belongs in it and what does not. Overlapping themes cause most coding
  disagreements, for example "slow reports" coded under reports or under
  speed.
- A response can carry several themes. Code what the person complains about
  or praises, not the product area they happen to name.
- Keep a short "other" list while coding. When more than about 5% of
  responses land there, add a theme and recode.

## Coding with a model

1. Code every response with the codebook. Give the definitions and examples
   in the prompt, and ask for themes from the list only, plus a sentiment.
2. Have a person code a sample: at least 30 responses, or 10% of the total,
   and include the ambiguous ones.
3. Compare the two with `--compare`. Kappa per theme reads roughly as: 0.8 or
   more is reliable, 0.6 to 0.8 is usable with care, and under 0.6 means the
   theme should not be reported until the definition or the prompt is fixed.
4. Read the disagreements. They usually show one confusable pair. Fix the
   definition, recode, and compare again.

## Reporting

- Give each share with its interval. With 40 responses, 30% means roughly
  between 20% and 47%.
- "NPS pull" is how far overall NPS would move if the people mentioning the
  theme were left out. It shows which themes hold the score down, not what
  causes it.
- Call a segment difference only when the test supports it, and say how many
  responses are in each segment.
- Quote real comments as examples. Never invent or paraphrase a quote.
