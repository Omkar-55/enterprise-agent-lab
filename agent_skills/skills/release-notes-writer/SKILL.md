---
name: release-notes-writer
description: Turns merged pull requests into customer-facing release notes - groups changes into breaking changes, security, new, improved and fixed, leaves out internal work, pulls each PR's release-note and migration text, flags customer-facing PRs with no release note and breaking changes with no migration step or date, then drafts the notes and lints the finished text for internal references (PR numbers, ticket keys, refactor or bump), missing "what you need to do" lines and missing version or date. Use when a user shares merged PRs, a changelog, a list of tickets or a git log and asks for release notes, a changelog, product update or what's new announcement.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: product-management
---

# Release notes writer

Release notes fail customers in two ways: they read like a commit log, or a
breaking change hides in the middle with no instructions. This skill groups
the work, finds the gaps, and checks the final text.

## Inputs

A JSON list of merged PRs: number, title, labels, merged_at, body. Labels drive
grouping (`breaking`, `security`, `feature`, `performance`, `enhancement`,
`bug`; internal: `chore`, `refactor`, `dependencies`, `ci`, `internal`,
`test`); `customer-facing` overrides internal. A PR body may hold
`Release note:` and `Migration:` paragraphs. With `gh`, an export looks like
`gh pr list --state merged --json number,title,labels,mergedAt,body`
(rename mergedAt to merged_at).

## Steps

1. Prepare:
   ```bash
   python3 scripts/release_notes.py prepare merged_prs.json --version 2.14.0 --date 2026-12-23 --format md
   ```
2. Resolve every warning: ask the PR author for a missing release note, and the
   owner for the migration step and date of each breaking change. Do not invent
   dates or limits.
3. Rewrite each line for customers following
   [references/style_guide.md](references/style_guide.md).
4. Lint and fix until it is ready:
   ```bash
   python3 scripts/release_notes.py lint notes.md
   ```
5. Hand over the notes, plus the list of internal PRs left out so a reviewer
   can confirm none of them changes customer behaviour.

## Rules

- Never publish or post the notes; the user does that.
- Nothing unreleased goes into external notes; if a PR is behind a flag that is
  still off, leave it out and say so.

## Example

`examples/merged_prs.json` holds eight synthetic payments-platform PRs.
`prepare` groups six customer-facing changes, leaves out a refactor and a
dependency bump, and raises two warnings:

- the disputes CSV export has no release-note text;
- dropping TLS 1.1 is breaking but gives no migration step or date.

`notes_final.md` passes the lint. `notes_weak.md` fails it: no version or
date, a ticket key and a PR number, "Refactor" and "Bumped" lines, a TODO,
and a breaking change with no action.
