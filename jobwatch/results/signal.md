# Job Watch: signal check of the agent's tools

218 open-job snapshots on 10 dates. Really late: 46 (21%); really over budget: 27 (12%); either: 62 (28%).

Each fact is tested against what it should predict. Precision: when it fires, how often is that really so? Recall: how many of those jobs does it catch? Lift: precision divided by the base rate (1.0 means the fact is no better than a guess).

| Fact (from the tools) | Predicts | Fires on | Precision | Recall | Lift | Mid/late precision | Mid/late recall |
|---|---|---|---|---|---|---|---|
| schedule: no-recovery projection > 5 days past promise | late | 23 | 39% | 20% | 1.9 | 39% | 29% |
| schedule: current slip larger than the buffer | late | 52 | 33% | 37% | 1.5 | 33% | 55% |
| schedule: >=40% of similar past jobs shipped late | late | 33 | 36% | 26% | 1.7 | 41% | 39% |
| parts: any critical line late or overdue | late | 154 | 22% | 74% | 1.0 | 23% | 100% |
| parts: last part lands after the latest safe date | late | 21 | 43% | 20% | 2.0 | 50% | 23% |
| hours: engineering pace > 1.2 | over | 10 | 20% | 7% | 1.6 | 33% | 13% |
| hours: build pace > 1.2 | over | 13 | 31% | 15% | 2.5 | 31% | 27% |
| forecast: latest EAC > 5% over quote | over | 53 | 26% | 52% | 2.1 | 25% | 87% |
| forecast: EAC rose since last month | over | 101 | 14% | 52% | 1.1 | 13% | 87% |
| forecast: material committed >8% above typical | over | 57 | 23% | 48% | 1.8 | 22% | 53% |

## The 8.1 false alarms: a late critical part

Mid/late jobs with a late or overdue critical part: 132, really late 31.
Of those, the last part still landed before the latest safe date on 118; really late: 24. Those are the alarms a PM would wave off.
