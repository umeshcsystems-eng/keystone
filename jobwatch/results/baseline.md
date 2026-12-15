# Job Watch backtest: `baseline`

10 as-of dates, 218 open-job snapshots, graded against the answer key (`python -m jobwatch backtest --with baseline`).

Headline: **balanced accuracy** (average of catching at-risk jobs and leaving fine jobs alone; flagging everything or nothing scores 0.50).

| Slice | Jobs | Balanced | Precision | Recall | F1 | Cause hit |
|---|---|---|---|---|---|---|
| All | 218 | **0.50** | 52% | 58% | 0.54 | 60% |
| Design released (mid/late) | 134 | **0.50** | 51% | 88% | 0.65 | 61% |
| Design not released (early) | 84 | **0.51** | 57% | 9% | 0.16 | 50% |
| Late only | 218 | **0.56** | 24% | 65% | 0.36 | |
| Over budget only | 218 | **0.61** | 64% | 38% | 0.48 | |

Reference points: a detector has to beat these to be worth anything.

| Trivial detector | Balanced | Precision | Recall | F1 |
|---|---|---|---|---|
| Flag every open job | 0.50 | 52% | 100% | 0.68 |
| Flag nothing | 0.50 | n/a | 0% | 0.00 |

## By date

| As of | Jobs | Balanced | Precision | Recall | F1 |
|---|---|---|---|---|---|
| 2024-09-30 | 18 | 0.61 | 46% | 86% | 0.60 |
| 2024-12-31 | 14 | 0.37 | 25% | 40% | 0.31 |
| 2025-03-31 | 25 | 0.41 | 45% | 36% | 0.40 |
| 2025-06-30 | 26 | 0.44 | 53% | 60% | 0.56 |
| 2025-09-30 | 22 | 0.47 | 62% | 57% | 0.59 |
| 2025-12-31 | 17 | 0.49 | 70% | 58% | 0.64 |
| 2026-03-31 | 27 | 0.62 | 73% | 65% | 0.69 |
| 2026-06-30 | 22 | 0.62 | 50% | 78% | 0.61 |
| 2026-09-30 | 25 | 0.57 | 46% | 60% | 0.52 |
| 2026-11-30 | 22 | 0.37 | 33% | 40% | 0.36 |

## Missed at-risk jobs after design release (8)

| As of | Job | Stage | Really | True cause |
|---|---|---|---|---|
| 2025-03-31 | J-25001 | design_release | ships 7 days late | build |
| 2025-03-31 | J-25002 | build_start | cost +33% | material |
| 2025-03-31 | J-25004 | build_start | cost +25% | material |
| 2025-06-30 | J-25021 | build_start | cost +36% | material |
| 2026-03-31 | J-26003 | build_start | cost +10% | engineering |
| 2026-03-31 | J-26006 | design_release | cost +52% | material |
| 2026-11-30 | J-26033 | design_release | ships 11 days late | engineering |
| 2026-11-30 | J-26037 | build_start | cost +43% | material |
