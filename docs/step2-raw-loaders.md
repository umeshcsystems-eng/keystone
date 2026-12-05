# Step 2: Raw-layer loaders, run tracking and health checks

**Goal:** copy both source systems into the warehouse's raw layer reliably: only what changed, exactly once, with a record of every run and checks that say when something is late, broken or wrong.

## What exists after this step

| Piece | File | Job |
| --- | --- | --- |
| Migration runner | `loaders/migrate.py` | Applies `warehouse/migrations/*.sql` in order, once each; refuses edited files (checksums) |
| Foundation | `001_foundation.sql` | `raw` and `ops` schemas, `ops.load_runs` (run log), `ops.watermarks` |
| ERP loader | `loaders/erp.py` | Hourly incremental copy of 12 ERP tables into `raw.erp_*` |
| Timekeeping loader | `loaders/timekeeping.py`, `002_timekeeping.sql` | Loads each daily CSV once into `raw.timekeeping_entries`; manifest in `ops.loaded_files` |
| Run log helper | `loaders/runlog.py` | Start / succeed / fail runs; read and move watermarks |
| Health checks | `loaders/health.py`, `003_health.sql` | 18 checks; history in `ops.health_results`; latest batch in `ops.v_latest_health`; webhook alerts |
| Cycle | `loaders/cycle.py` | ERP + files + health in one command: what a scheduler runs |
| Simulator | `simulate.py` | Advances the company day by day and runs a cycle after each day |

```
python -m loaders migrate | erp | timekeeping | health | cycle | runs
python simulate.py --days 7
```

## Two sources, two loading patterns

| | ERP (database) | Timekeeping (files) |
| --- | --- | --- |
| Pattern | **Watermark**: copy rows with `updated_at` after the last copied timestamp | **Manifest**: load every file not yet listed in `ops.loaded_files` |
| Duplicates prevented by | Unique key on (primary key, `updated_at`) + `ON CONFLICT DO NOTHING` | Primary key on (file name, line number) + the manifest |
| Overlap safety | 1-hour **lookback** re-read on every run | Not needed: files are whole units |
| Change in source structure | New column → added to raw automatically (schema drift) | Unexpected header → file refused (columns are positions, not names) |
| Changed after load | New version stored (that's what history is for) | Refused: landed files must never change; checksum comparison |

## Design decisions worth defending

**Raw is text and append-only.** Raw stores every value as text and keeps every version of every row. A bad value in the source can never break a load, and you can always answer "what did this look like before?" Type conversion and choosing the latest version happen in staging (Step 3), where a mistake can be fixed and re-run without re-extracting anything.

**One transaction per unit of work.** For each ERP table: rows inserted + watermark moved + run marked succeeded, all or nothing. For each file: rows + manifest entry + run status, all or nothing. A crash can never leave the bookmark ahead of the data.

**Run row committed first.** A run is written as `running` *before* work starts. If the process dies, that row stays `running`, and the `stuck_runs` check reports it after 30 minutes. Without this, a crash would leave no trace at all.

**Upper bound captured at the start.** The ERP loader reads `max(updated_at)` before extracting and copies up to exactly that point. Rows that change during the run belong to the next run, and nothing is half-included.

**Failures are isolated.** One failing ERP table is recorded and the other eleven still load; one bad file is refused and the rest still load. The command exits with code 1 so the scheduler notices.

**Reconciliation, not just "the job ran".** Health compares the number of primary keys in the ERP with distinct keys in raw, per table. A green run log can still hide missing data; reconciliation cannot.

## Health checks

| Check | Subject | WARN when | FAIL when |
| --- | --- | --- | --- |
| `stuck_runs` | all pipelines | | a run is `running` for more than 30 min |
| `last_success_age` | erp | no success for 2 h | no success for 26 h |
| `last_success_age` | timekeeping | no success for 26 h | no success for 50 h |
| `erp_table` | each of 12 tables | source has rows changed after the watermark | latest load failed, or key counts don't reconcile |
| `timekeeping_files` | pending | files waiting to load | |
| `timekeeping_files` | changed_after_load | | a loaded file's checksum changed |
| `timekeeping_files` | missing_from_landing | a loaded file disappeared from the folder | |

Set `ALERT_WEBHOOK_URL` to a Slack or Teams incoming-webhook URL and failures are posted there too.

## Useful queries

```sql
-- warehouse database
SELECT * FROM ops.v_latest_health WHERE status <> 'ok';                 -- anything needing attention
SELECT pipeline, status, count(*) FROM ops.load_runs GROUP BY 1, 2;    -- run history summary
SELECT * FROM ops.watermarks ORDER BY source_object;                    -- where each ERP table is up to
SELECT po_line_id, received_date, updated_at, _run_id                   -- every version of one row
FROM raw.erp_po_lines WHERE po_line_id = '5802' ORDER BY updated_at;
SELECT count(*) AS rows, count(DISTINCT entry_id) AS entries            -- duplicates and corrections kept
FROM raw.timekeeping_entries;
```

## Questions Jon might ask, and your answers

- **Why a watermark and not a full copy every hour?** "Cost and load on the source. A full copy re-reads every row; incremental reads only what changed, and the `updated_at` index makes that query cheap."
- **What can a watermark miss?** "Hard deletes, and changes made without touching `updated_at`. The key-count reconciliation catches deletes; for the rest I'd add a periodic full reconciliation, or use change data capture from the database log."
- **Why the lookback window?** "A transaction can commit after my run read the source but carry an earlier `updated_at`. Re-reading the last hour picks those up, and the unique key throws away the duplicates."
- **Why keep duplicates in raw?** "Raw is evidence. If I de-duplicate on load and my rule is wrong, the data is gone. In staging the rule is a view I can fix and re-run."
- **How would you schedule this in production?** "Run `python -m loaders cycle` hourly with cron, GitHub Actions or an orchestrator like Airflow; the exit code and webhook alert handle failures. Each run is idempotent, so a retry is always safe."
- **What happens if two cycles overlap?** "Today they'd both try to load the same window; the unique keys stop duplicates, but it wastes work. In production I'd take a Postgres advisory lock at the start of a cycle so only one runs at a time."
