# Job Watch backtest: `baseline`

10 as-of dates, 218 open-job snapshots, graded against the answer key (`python -m jobwatch backtest --with baseline`).

| Slice | Jobs | Precision | Recall | F1 | Cause hit |
|---|---|---|---|---|---|
| All | 218 | 33% | 66% | 0.44 | 68% |
| Design released (mid/late) | 134 | 31% | 92% | 0.47 | 70% |
| Design not released (early) | 84 | 57% | 18% | 0.28 | 50% |

Reference points: a detector has to beat these to be worth anything.

| Trivial detector | Precision | Recall | F1 |
|---|---|---|---|
| Flag every open job | 28% | 100% | 0.44 |
| Flag nothing | n/a | 0% | 0.00 |

## By date

| As of | Jobs | Precision | Recall | F1 |
|---|---|---|---|---|
| 2024-09-30 | 18 | 31% | 100% | 0.47 |
| 2024-12-31 | 14 | 25% | 67% | 0.36 |
| 2025-03-31 | 25 | 36% | 57% | 0.44 |
| 2025-06-30 | 26 | 35% | 67% | 0.46 |
| 2025-09-30 | 22 | 38% | 56% | 0.45 |
| 2025-12-31 | 17 | 50% | 71% | 0.59 |
| 2026-03-31 | 27 | 40% | 86% | 0.55 |
| 2026-06-30 | 22 | 21% | 75% | 0.33 |
| 2026-09-30 | 25 | 23% | 60% | 0.33 |
| 2026-11-30 | 22 | 25% | 43% | 0.32 |

## Missed at-risk jobs after design release (3)

| As of | Job | Stage | Really | True cause |
|---|---|---|---|---|
| 2025-03-31 | J-25001 | design_release | ships 7 days late | build |
| 2025-06-30 | J-25021 | build_start | cost +11% | material |
| 2026-11-30 | J-26033 | design_release | ships 11 days late | engineering |
