# Step 1: Simulated source systems

**Goal:** give the warehouse something real to copy. A warehouse project is only as convincing as its source data, so Step 1 builds a fictional company whose systems behave like real ones: they change every day, they have keys and timestamps, and they contain mistakes.

## What exists after this step

| Piece | File | What it is |
| --- | --- | --- |
| Postgres server | `docker-compose.yml` | One server, two databases: `erp` (the source) and `warehouse` (what we build next). The image includes pgvector for Step 5. |
| ERP schema | `source_erp/schema.sql` | 12 typed tables with primary keys, foreign keys and an `updated_at` column on every table |
| World builder | `generator/world.py` | Generates the company's entire history from one seed, including the future |
| As-of view | `generator/materialize.py` | Shows what the systems contain on a given date, plus the daily timekeeping export with injected problems |
| Sync | `generator/sync.py` | Upserts the as-of snapshot into the ERP and writes the CSV files |
| CLI | `generator/__main__.py` | `init`, `run --as-of`, `advance --days`, `status`, `reset` |
| Tests | `tests/test_generator.py` | Proves determinism, no future leakage, and realistic outcomes |

## The two source systems

**1. The ERP** (copied hourly in Step 2). Grain of each table, meaning what one row represents:

| Table | One row per | Changes over time? |
| --- | --- | --- |
| customers | customer | new customers appear |
| employees | employee | hires; terminations fill in `termination_date` |
| vendors, items | vendor, purchasable part | static (migrated at go-live) |
| quotes | quote | `status` moves open → won or lost |
| jobs | job (one machine) | `status` active → shipped → closed; `actual_ship_date` fills in |
| job_milestones | job × milestone | `actual_date` fills in as milestones happen |
| bom_lines | part on a job's bill of materials | appear as design is released |
| purchase_orders, po_lines | PO, PO line | receipts fill in; PO status open → partial → received |
| invoices | invoice | `paid_date` fills in |
| job_forecasts | job × month | PM enters estimate-to-complete each month |

**2. Timekeeping** (loaded daily in Step 2). One CSV per day, `data/landing/timekeeping/YYYY/MM/time_entries_YYYYMMDD.csv`, holding every time entry *submitted* that day:

```
entry_id,employee_id,work_date,job_number,labor_code,hours,submitted_at
123330,E1031,2026-11-23,J-26018,SERVICE,5.0,2026-11-24 23:06:00
```

## Key ideas, in plain words

**Deterministic simulation.** The whole world comes from one seed (`SEED = 1998` in `config.py`), so everyone who runs the code gets identical data. That matters because tests, demos and Step 4's data-quality checks can assert exact results. Faker is pinned in `requirements.txt` because its output changes between versions.

**"As of" snapshots.** The world is generated once for the whole timeline. `materialize.py` then hides every fact whose date is after the as-of date. Moving as-of forward one day reveals one day of events: new time files, received parts, completed milestones. That is how a static script imitates a live business.

**Upsert and idempotency.** `sync.upsert` inserts new rows and updates only rows whose content changed (`IS DISTINCT FROM`, which also treats NULLs correctly). Running the same as-of twice changes nothing: the operation is **idempotent**. Your HCL loads used MERGE for the same reason.

**updated_at, the incremental-load contract.** Each row's `updated_at` is the date of its latest visible change. In Step 2 the warehouse asks the ERP for `WHERE updated_at > last_watermark`, copying only what changed instead of everything every hour. Each table has an index on `updated_at` so that query stays fast.

**Cause and effect.** The data is not random noise. Engineering overruns push design release; long-lead parts are ordered at kickoff and the rest after design release; each part category has one chronically late vendor; late parts push the build; late shipments push the FAT and SAT invoices, which delays cash. When the assistant is asked "why are jobs late?" in Step 6, there is a real, discoverable answer.

**Deliberately messy data.** Real sources are messy, and a data engineer's value shows in how they handle it. `data/answer_key/injected_issues.csv` lists every planted problem. Step 4's checks must find all of them, which turns data quality into a measurable test instead of a claim.

| Injected problem | Where | What the warehouse must do |
| --- | --- | --- |
| Duplicate rows in a file | timekeeping | De-duplicate on entry_id |
| Late corrections: same entry re-sent days later with new hours | timekeeping | Keep the latest version by submitted_at |
| Job number formatting (` j-24017 `) | timekeeping | Trim and upper-case before joining |
| Unknown job number (typo) | timekeeping | Quarantine; don't silently drop hours |
| Hours out of range (negative, > 16) | timekeeping | Flag and exclude from facts |
| Entries after an employee's termination | timekeeping | Flag |
| PO line received before it was ordered | ERP | Flag |
| PO line with no promised date | ERP | Exclude from on-time-delivery measures, and count them |
| Item with no unit cost | ERP | Flag; fall back to PO line cost |
| Same customer entered twice | ERP | Flag for master-data cleanup |

## Try it yourself (15 minutes)

```sql
-- Connect: make psql-erp   (or: docker exec -it keystone-postgres psql -U keystone -d erp)

-- 1. Which robot vendor is late most often?
SELECT v.name, COUNT(*) AS lines,
       ROUND(AVG(pl.received_date - pl.promised_date), 1) AS avg_days_late
FROM erp.po_lines pl
JOIN erp.purchase_orders po USING (po_id)
JOIN erp.vendors v USING (vendor_id)
WHERE v.category = 'Robot' AND pl.received_date IS NOT NULL AND pl.promised_date IS NOT NULL
GROUP BY v.name ORDER BY avg_days_late DESC;

-- 2. On-time delivery by machine type
SELECT machine_type, COUNT(*) AS shipped,
       ROUND(100.0 * AVG((actual_ship_date <= promised_ship_date)::int), 0) AS on_time_pct
FROM erp.jobs WHERE actual_ship_date IS NOT NULL
GROUP BY 1 ORDER BY 3;

-- 3. See incremental changes: run `python -m generator advance --days 1`, then
--    count rows that changed on the simulator's current day
WITH today AS (SELECT value::date AS d FROM sim.state WHERE key = 'as_of')
SELECT 'po_lines' AS tbl, COUNT(*) FROM erp.po_lines, today WHERE updated_at::date = today.d
UNION ALL
SELECT 'purchase_orders', COUNT(*) FROM erp.purchase_orders, today WHERE updated_at::date = today.d;
```

## Questions Jon might ask, and your answers

- **Why simulate instead of using a public dataset?** "No public dataset has engineer-to-order project data with quotes, BOMs, POs, labor and milestones linked together. Simulating it let me control the realism, plant known problems, and test that my pipeline catches them."
- **How do you know the data is realistic?** "Tests assert guard rails: on-time delivery between 30% and 80%, job counts in range, margins around 25–30%, daily hours capped at 11. The generator also builds in cause and effect, so analysis finds real patterns."
- **Why the updated_at column?** "It's the contract for incremental loads. The warehouse copies only rows changed since its last watermark, which is what makes an hourly copy cheap."
- **What would differ with a real ERP?** "Deletes and back-dated changes. A real ERP can hard-delete rows or change data without touching updated_at, so I'd add a periodic full reconciliation of row counts and key sets, or use change data capture from the database log."

## Before Step 2

1. Run the quick start and the three queries above.
2. Read `materialize.py` top to bottom; it's the shortest file and explains the whole simulation.
3. Open one CSV in `data/landing/timekeeping/` and find an injected problem using `data/answer_key/injected_issues.csv`.
