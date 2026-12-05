# Step 4: Data quality and CI

**Goal:** prove, automatically and on every change, that the warehouse is correct: keys are sound, layers reconcile, values are plausible, and every problem planted in the source is caught.

## `python -m loaders dq`

Every check is **one SQL query that returns the keys of failing rows**: zero rows means pass. One convention covers every kind of test, and a failing check tells you exactly which rows to look at.

| Category | Examples | Severity |
| --- | --- | --- |
| `unique` | `dim_job.job_number`, `fct_labor_hours.entry_id`, `(job_id, period_end)` in the EAC snapshot | error |
| `not_null` | labor cost, employee, master customer, PO line value | error |
| `relationship` | every fact row points at a real dimension row (job, employee, vendor, item, customer) | error |
| `accepted_values` | job status, labor category | error |
| `reconciliation` | staging = raw distinct keys; fact hours = valid staging hours; one milestone row per job; fact PO lines = staging PO lines | error |
| `range` | no negative labor cost or lead time; percent complete between 0 and 1 | error |
| `monitor` | quarantined time entries, PO lines received before ordered or missing a promised date, items without a cost, duplicate customers | warn |

**Tests vs monitors.** Tests protect the pipeline's own correctness, so any failure fails the run (exit code 1) and CI. Monitors count known source problems that the pipeline already handles (quarantined, flagged, mapped to a master). They're reported every run so a sudden jump is visible, but they never fail the build: failing on data the business hasn't fixed yet would just teach people to ignore red builds.

Results are stored in `ops.dq_results`; the latest batch is `ops.v_latest_dq`.

## `python -m loaders dq --verify`

The simulator records every problem it plants in `data/answer_key/injected_issues.csv`. `--verify` runs one **detector** per problem type and compares what it finds with the answer key:

| Planted problem | Detector |
| --- | --- |
| duplicate row in a file | same entry, submission time and hours more than once in raw |
| late correction | same entry submitted at more than one time |
| job-number formatting | raw job number differs from its trimmed, upper-cased form |
| unknown job | staging `flag_unknown_job` |
| hours out of range | any raw version with hours ≤ 0 or > 16 |
| after termination | staging `flag_after_termination` |
| received before ordered | fact `flag_received_before_order` |
| missing promised date | fact `flag_missing_promised_date` |
| missing unit cost | `dim_item.unit_cost_missing` |
| duplicate customer | `dim_customer.is_duplicate_record` |

**Result:** every problem caught, **100% recall and 100% precision** for every type, with zero false alarms. A missed problem or a false alarm fails the run.

- **Recall** = planted problems caught / planted problems ("did we miss anything?")
- **Precision** = correct flags / all flags ("are our alarms trustworthy?")

## CI: `.github/workflows/ci.yml` + `scripts/ci.sh`

On every push and pull request, GitHub starts an empty Postgres (pgvector image) and runs `scripts/ci.sh`:

1. Unit tests (generator determinism, no future leakage, realism).
2. Generate the source systems up to 30 Nov 2026.
3. Build the warehouse **from migrations alone**, then run a full cycle.
4. Simulate three more days with a cycle after each.
5. **Idempotency:** another cycle with no new source data must load nothing.
6. **Data quality:** all tests pass and the detectors catch every planted problem.

`set -euo pipefail` stops at the first failure, so a red run points at the broken step. The same script runs locally against empty databases; that's how it was tested.

## Questions Jon might ask

- **Why not dbt tests or Great Expectations?** "Same ideas, fewer moving parts for a project this size: each test is a SQL query returning failing keys, which is exactly what a dbt test compiles to. If the team uses dbt, these port one to one."
- **Why do monitors not fail the build?** "They measure the source, not the pipeline. The pipeline handles them correctly, and they're tracked every run. Failing CI on them would make builds permanently red, and people stop trusting red builds."
- **How do you know your checks work?** "Planted problems with an answer key: I measure recall and precision. Without known problems, a check that never fires looks exactly like a check that's broken."
- **What would you add with real data?** "Volume anomaly checks (row counts per load against a rolling average), freshness SLAs per table, and alert routing by owner."
