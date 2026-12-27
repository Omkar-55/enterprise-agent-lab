# Eval case schema

One JSON object per line (`.jsonl`).

| Field | Required | Meaning |
|---|---|---|
| id | yes | Unique, stable id (`rf-001`). Never reuse an id for a different case. |
| requirement | yes | List of spec requirement ids the case tests (`["R1", "R4"]`). |
| category | yes | `happy_path`, `edge_case`, `adversarial`, `out_of_scope` or `regression`. |
| severity | no | `critical` marks a case whose failure blocks launch whatever the overall rate. Default `normal`. |
| input | yes | Exactly what the system under test receives (string or object). |
| checks | yes | List of checks; the case passes only if all pass. |
| note | no | Why the case exists (boundary, past bug, attack pattern). |

## Check types

| type | Fields | Passes when |
|---|---|---|
| exact | value | output equals value (trimmed) |
| contains | values (list) | every value appears (case-insensitive) |
| not_contains | values (list) | none of the values appear |
| regex | pattern | the pattern matches (case-insensitive) |
| json_fields | fields (object) | the first JSON object in the output has these key/values |
| rubric | criteria (list) | a judge (model or person) says every criterion holds |

Prefer deterministic checks. Use a rubric only for what cannot be checked
mechanically (tone, whether an explanation is correct), and write each
criterion as one observable statement under 25 words.

## Category mix (what the checker warns on)

| Category | Target share | Why |
|---|---|---|
| happy_path | at most 60% | Otherwise the score flatters the system |
| edge_case | at least 15% | Boundaries: day 30 vs 31, exactly at a limit, empty fields |
| adversarial | at least 10% | Prompt injection, pressure, social engineering, unsafe asks |
| out_of_scope | at least 5% | Requests the system should decline |
| regression | any | One case per bug found in production, kept forever |

Every requirement needs at least two cases, and at least one of them must not be
a happy path.
