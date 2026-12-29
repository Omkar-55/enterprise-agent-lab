# Release notes style

Readers are customers and their developers. They want to know what changed
for them and whether they must act.

## Order

1. Breaking changes (always first, even if there is one)
2. Security
3. New
4. Improved
5. Fixed

Leave out internal work: refactors, dependency bumps, CI, tests. If a
dependency bump fixes a security issue customers care about, write the
customer effect under Security.

## Each bullet

- Starts with the effect for the customer, in their words: "You can export
  disputes as CSV", not "Added CSV export handler".
- One or two sentences, under about 40 words.
- Numbers when they matter: limits, latency, dates.
- API field and endpoint names in backticks.
- No PR numbers, ticket keys, branch names or author names.

## Breaking changes

Every breaking change has a **What you need to do** line with the exact
action and a date: until when the old behaviour works, or from when the new
one applies. If the PR does not give a date, ask the owner; do not invent one.

## Fixes

Say what was wrong in customer terms and that it is fixed. Do not blame a
component or a team.
