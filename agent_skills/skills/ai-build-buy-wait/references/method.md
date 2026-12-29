# Method

## Fields

| Field | Meaning |
|---|---|
| tasks_per_month | how many times a month the feature does its job |
| value_per_task_inr | what one task is worth: time saved times cost of that time, or revenue per task |
| requirements.min_quality_pct | the lowest quality on your test set you will accept |
| requirements.data_in_india | yes if the data must stay in India |
| requirements.launch_by_month | the latest month the feature may launch, counted from now |
| requirements.differentiating | yes if the feature sets you apart; a bought tool is open to competitors too |
| options.build / options.buy | setup_cost_inr, monthly_fixed_inr, cost_per_task_inr, quality_pct, months_to_launch, data_in_india; buy may add exit_cost_inr |
| options.wait | months to wait, expected_cost_drop_pct on cost per task, applies_to build or buy |

## Sums

For each option, monthly net after launch = tasks × (value − cost per task) − monthly fixed. Net value over the horizon
= (horizon − months to launch) × monthly net − setup. Payback is the first month the running total is at or above
zero. Wait is the chosen option started after the wait, with the lower cost per task; its launch month is the wait plus
the option's own time to launch.

The crossover volume is where build and buy are worth the same over the horizon. Above it the one with the lower cost
per task is worth more. A lead under 5% of the best option's value is reported as a close call.

## What it leaves out

Risk of the build running late, vendor price rises, the cost of people's time to manage a vendor, and the value of
learning. Name these to the team when the answer is a close call.
