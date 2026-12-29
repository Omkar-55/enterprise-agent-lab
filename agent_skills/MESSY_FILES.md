# What messy files taught us

The skills in this folder were each built and tested on a clean example. Then every skill got files written the way
real exports arrive: dates in another format, names in capitals, figures with commas and currency marks, a byte-order
mark from Excel, a query still inside the code fence it was pasted with. This page pulls together what those rounds
showed. Every number here is in the [README](README.md#held-out-messy-inputs-what-the-goldens-dont-show) and the
skill's own `heldout/RESULTS.md`.

## How the rounds were run

- Each round's files and expected answers were pushed before any fix that used them, so the commit history shows
  the tests landing ahead of the fixes. It does not show that they were written before the scripts were first run on
  them: for most skills, rounds 1 and 2 arrived in the same commit as their first-run results.
- Once a round was used to make fixes, it counted as seen. The next round, on new files, was the honest number.
- In the later rounds, each case rewrote the skill's clean example without changing what it says, so the expected
  answer was the clean answer. Where a slip made a value unreadable, the expected answer was that the script says so.

## The before and after numbers

| Group | First round, before fixes | Next round, before fixes | Latest round |
|---|---|---|---|
| Six featured skills | 25 of 41 | 10 of 29 | 24 of 29 after round 1 fixes; PRD lint and retrieval round 3 went from 2 of 8 to 8 of 8 and 3 of 5 to 5 of 5 |
| Six more skills | 20 of 29 | 10 of 24 | Round 3 went from 1 of 13 to 10 of 13; round 4: expense audit 1 of 5 to 4 of 5, bank statements 2 of 3 to 3 of 3 |
| Five skills inside the chained workflows | 10 of 20 | 4 of 15 | Round 2 stayed at 4 of 15 after round 1 fixes; round 3 went from 1 of 11 to 10 of 11 |
| Three skills held out from the start | 7 of 7, 8 of 8 and 8 of 8 | 3 of 3 each | No fixes needed |
| Last eleven skills, with the shared readers | 14 of 33 | 12 of 22 | Round 3, run once after the fixes: 19 of 22 |

## The shared causes

Almost every miss came from one of six causes. None of them is about the data being wrong; each is about the same
fact being written another way.

1. **Dates.** Day-first dates (24/12/2026), month names (24-Dec-2026), and a time after the date.
2. **Names and codes.** Capitals, lower case, a trailing space or full stop: e01 and E01, "Sara Lim." and Sara Lim,
   sku-oil-1l and SKU-OIL-1L.
3. **Amounts.** Commas (25,600 and 1,20,000), currency marks (₹, Rs., $), brackets for negatives, percent signs, and
   counts exported as text or as 50112.0.
4. **Yes and no.** Y, Yes, TRUE, Approved, No and pending in a column the script read as one exact word.
5. **Labels and headers.** Title case and spaces (Qty Ordered), synonyms (Photo for photograph, Today for a baseline
   column), a codebook label instead of its key, and labels with a prefix.
6. **File artefacts.** Byte-order marks, Windows line ends, blank rows, rows of bare commas, repeated header rows, a
   block of totals under the table, and code fences around pasted text.

These now live in one tested file, [`shared/_messy.py`](shared/_messy.py), and each skill that uses it carries a copy
that a test keeps identical.

## Fixing one spelling misses the next

The clearest lesson came from the chained-workflow skills. After fixes from round 1, round 2 did not move at all: 4 of
15 before and 4 of 15 after. Each fix had covered the spelling in front of it, and round 2 used different ones. The PRD
lint showed the same thing earlier: after round 1 fixes it still scored 1 of 5 on new files, because it had learned
bold headings but not headings ending in a colon or underlined.

What worked was reading by shape and meaning rather than by list: a heading is a short line standing alone that names a
section, whatever its punctuation; a baseline column is any word for "now"; a name is the same name ignoring case,
punctuation and spacing. Those broader fixes are what moved round 3 to 10 of 11 and 8 of 8.

## Which misses would have cost money or misled

Some misses gave a confident wrong answer, and those were fixed first:

- A cost log row with more cached tokens than input tokens was priced too low.
- Success written as Y was counted as a failure.
- A contract quote that contradicted its extracted notice period went through without a flag.
- Retrieval labels in a different case from the run's ids made every metric 0.
- The same hotel night was not caught as a duplicate when one claim wrote the hotel with "The" in front.

One later miss would have misled: release notes read PR labels written with a prefix (type: bug) as unlabelled, so
two breaking changes sat under Improved. It was fixed against a new round pushed first (0 of 3 before, 3 of 3 after):
labels are now read by meaning, whatever the prefix or emoji.

## Which misses fail safe

The rest of the remaining misses stop or ask rather than answer:

- The expense audit queries Grade 2 as an unknown grade instead of approving it.
- Bank statements stop on a transaction with an impossible date, because skipping it could change the income.
- The SOC 2 check reports evidence marked "Signed off" as not approved.
- The supply chain check stops on a scan time written 27/12/2026 18:00, with an error naming the shipment.
- Release notes listed a PR whose note was marked Release-note: among the notes to ask its author for (now read).

## The rule that came out of it

When a script cannot be sure, it says so instead of returning a confident number. In practice that means three
things. Read a value when the way it is written leaves one meaning. Stop with a one-line error naming the value when it
does not, and never turn an unreadable amount into zero or guess a month-first date. And when the script did read
something differently from the file, such as a renamed header or dropped empty rows, say so in the output.

## A blind round

The rounds above share one weakness: the same person wrote the tests and the scripts. A helper that had not seen the
code then wrote 39 cases for eight skills from their documentation alone. The first run was 28 of 39. Eight failed
cases failed on one gap, an exit code the docs did not state; four real bugs turned up (a leaked email in a quoted sentence, a missed close call,
a per-dozen quote not rounded to whole dozens, and a deal from before the period dropped without a word). The lesson:
tests written by the builder pass the traps the builder thought of, and the docs are part of what gets tested.

## Limits

The same person wrote the scripts, the fixes and every round of files, so later rounds are new files rather than a
blind test. Seven expected results in the early rounds were corrected because the case itself was wrong, and one file
in a later round was corrected before it was run against any fix; each RESULTS.md says which. The next real test is a
round built from real exports by someone else.
