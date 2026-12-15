# Job Watch backtest: `facts`

10 as-of dates, 218 open-job snapshots, graded against the answer key (`python -m jobwatch backtest --with facts`).

Headline: **balanced accuracy** (average of catching at-risk jobs and leaving fine jobs alone; flagging everything or nothing scores 0.50).

| Slice | Jobs | Balanced | Precision | Recall | F1 | Cause hit |
|---|---|---|---|---|---|---|
| All | 218 | **0.72** | 70% | 81% | 0.75 | 71% |
| Design released (mid/late) | 134 | **0.75** | 69% | 97% | 0.81 | 69% |
| Design not released (early) | 84 | **0.66** | 71% | 57% | 0.63 | 76% |
| Late only | 218 | **0.61** | 33% | 46% | 0.39 | |
| Over budget only | 218 | **0.70** | 61% | 73% | 0.66 | |

Reference points: a detector has to beat these to be worth anything.

| Trivial detector | Balanced | Precision | Recall | F1 |
|---|---|---|---|---|
| Flag every open job | 0.50 | 52% | 100% | 0.68 |
| Flag nothing | 0.50 | n/a | 0% | 0.00 |

## By date

| As of | Jobs | Balanced | Precision | Recall | F1 |
|---|---|---|---|---|---|
| 2024-09-30 | 18 | 0.79 | 67% | 86% | 0.75 |
| 2024-12-31 | 14 | 0.68 | 50% | 80% | 0.62 |
| 2025-03-31 | 25 | 0.69 | 68% | 93% | 0.79 |
| 2025-06-30 | 26 | 0.61 | 67% | 67% | 0.67 |
| 2025-09-30 | 22 | 0.67 | 77% | 71% | 0.74 |
| 2025-12-31 | 17 | 0.76 | 85% | 92% | 0.88 |
| 2026-03-31 | 27 | 0.78 | 87% | 76% | 0.81 |
| 2026-06-30 | 22 | 0.85 | 69% | 100% | 0.82 |
| 2026-09-30 | 25 | 0.72 | 64% | 70% | 0.67 |
| 2026-11-30 | 22 | 0.66 | 56% | 90% | 0.69 |

## Missed at-risk jobs after design release (2)

| As of | Job | Stage | Really | True cause |
|---|---|---|---|---|
| 2025-06-30 | J-25018 | design_release | ships 10 days late, cost +18% | build, material |
| 2026-03-31 | J-26002 | build_start | ships 7 days late, cost +19% | material, parts |
