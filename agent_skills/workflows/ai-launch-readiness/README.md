# AI launch readiness

**The job:** an AI feature is leaving pilot, and four teams each check a
different thing. Product owns the PRD, engineering the eval results, search
the retrieval quality, and finance the run cost. This workflow runs four
skills and puts their answers on one page with a go or no-go:

| Gate | Skill | Passes when |
|---|---|---|
| PRD | [prd-launch-brief](../../skills/prd-launch-brief) | lint score of 80 or more and no high issues |
| Answer quality | [eval-case-writer](../../skills/eval-case-writer) | eval pass rate of 90% or more and no critical case failing |
| Retrieval | [rag-retrieval-eval](../../skills/rag-retrieval-eval) | hit@5 of 90% or more overall and for every question type |
| Cost | [llm-cost-latency](../../skills/llm-cost-latency) | monthly cost at launch traffic within budget |
| Latency and reliability | llm-cost-latency | p95 latency and success rate within limits |

The thresholds live in `data/launch_criteria.json`, taken from the PRD's
evaluation plan. Answer quality, retrieval and cost block the launch. The PRD
and latency gates become launch conditions.

```bash
python3 run_launch_readiness.py --format md
```

## What comes out (synthetic help desk assistant in `data/`)

```text
# Launch readiness: NO GO

Blocked by: answer_quality, retrieval. Conditions: prd.

| Gate | Status | Evidence |
| prd | FAIL (condition) | lint score 96; 1 high issue(s): No kill switch or rollback |
| answer_quality | FAIL (blocking) | pass rate 83% (bar 90%); critical failures: hd-03, hd-05; requirements below bar: R4 |
| retrieval | FAIL (blocking) | hit@5 74% overall; by question type how-to 100%, numeric 0%, policy 100% |
| cost | PASS | USD 802 a month at 40x pilot traffic (budget USD 1,000); prices are placeholders until replaced |
| latency_reliability | PASS | helpdesk_answer: p95 5,920 ms (max 6,000), success 98.4% (min 98%) |
```

(Fix and owner columns trimmed here.)

Two of the gates tell one story. The failing critical eval cases are the
hotel limit and the cab cap, under requirement R4, "exact amounts as written
in the policy". The retrieval gate shows why: the new retriever finds none of
the numeric questions' source documents. The fix is in search, not in the
prompt. Cost and latency pass, but latency is close to its limit.

## Data

- `prd.md`: the PRD, which has no kill switch in its rollout plan.
- `eval_cases.jsonl` and `eval_outputs.jsonl`: 12 eval cases and the pilot's
  answers.
- `qrels.csv`, `queries.csv` and `retrieval_run.csv`: retrieval labels and the
  pilot retriever's results.
- `llm_requests.csv` and `prices.json`: a week of pilot calls for 200
  employees, with placeholder prices. Launch is 8,000 employees, so 40x the
  traffic.

## Limits

- The prices are placeholders, so the cost gate shows the method, not a real
  bill.
- Gates measure what was tested. A pass is not proof the feature is safe:
  read the failures, and look at a production sample after launch.
- All data is synthetic.

## How far to trust the inputs

The four skills this workflow chains each have held-out messy inputs, written before the scripts were run on them:
prd-launch-brief 4 of 7, eval-case-writer 2 of 6, rag-retrieval-eval 5 of 6, llm-cost-latency 3 of 6. The misses
matter here: a PRD pasted with bold-text headings scores 0, and a cost log with more cached tokens than input tokens
is priced too low. See [Held-out messy inputs](../../README.md#held-out-messy-inputs-what-the-goldens-dont-show).
