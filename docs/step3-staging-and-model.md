# Step 3: Staging and the Kimball model

**Goal:** turn raw copies into a model people can trust and query: typed and de-duplicated staging, then a Kimball star schema of dimensions, facts and snapshots.

## Layers

| Layer | Objects | Rule |
| --- | --- | --- |
| `raw` | `erp_*`, `timekeeping_entries` | Exactly what arrived: text, every version, every line |
| `staging` | `stg_*` views, `quarantine_time_entries` | Fix **format**, never meaning: latest version, real types, trimmed text, quality flags |
| `marts` | `dim_*`, `fct_*` materialized views | Business rules: masters, costs, lateness, estimate at completion |

`python -m loaders build` refreshes every mart in dependency order **in one transaction**, so all marts always reflect the same moment. The cycle runs it after every load.

## Staging

**ERP (`005`).** One view per table: `DISTINCT ON (key) … ORDER BY updated_at DESC` keeps the newest version; columns are cast to their types; text is trimmed. Counts equal the ERP exactly.

**Timekeeping (`006`).** The messiest source. The latest submission wins (`DISTINCT ON (entry_id) ORDER BY submitted_at DESC`), which collapses duplicates and applies late corrections. Job numbers are normalized (`upper(trim(...))`). Each entry is then checked and **flagged, never deleted**:

| Flag | Meaning | Caught (vs answer key) |
| --- | --- | --- |
| `job_number_reformatted` | `' j-24017 '` became `'J-24017'` | 781 / 781 |
| `flag_unknown_job` | job number doesn't exist | 62 / 62 |
| `flag_hours_out_of_range` | hours ≤ 0 or > 16 | 41 / 41 |
| `flag_after_termination` | work dated after the employee left | 4 / 4 |
| `versions_received > 1` | duplicates + corrections | 730 / 730 |

Invalid entries appear in `staging.quarantine_time_entries` with readable reasons: a work list, not a silent loss.

**Performance:** the CTEs are `MATERIALIZED`. Without that, `WHERE is_valid` made the planner re-scan lookups per row: over 2 minutes, versus 0.36 s.

**Migrations own the schema (`004`).** Testing migrations against an empty database showed the staging views depended on raw tables the loader created at run time. `004` declares them, so the warehouse builds from migrations alone (needed for CI).

## The star schema

```mermaid
erDiagram
    dim_date ||--o{ fct_labor_hours : date_key
    dim_employee ||--o{ fct_labor_hours : employee_id
    dim_job ||--o{ fct_labor_hours : job_id
    dim_job ||--o{ fct_po_lines : job_id
    dim_vendor ||--o{ fct_po_lines : vendor_id
    dim_item ||--o{ fct_po_lines : item_id
    dim_job ||--o{ fct_invoices : job_id
    dim_customer ||--o{ dim_job : customer_id
    dim_job ||--|| fct_job_milestones : job_id
    dim_job ||--o{ fct_job_financials_monthly : job_id
```

| Table | Type | Grain | Notes |
| --- | --- | --- | --- |
| `dim_date` | dimension | day, 2023–2028 | `is_workday`, `is_holiday` (same rules as the generator) |
| `dim_customer` | dimension | customer record | Duplicates (same normalized name + state) map to `master_customer_id` = oldest record |
| `dim_employee`, `dim_vendor`, `dim_item` | dimension | one per entity | Type 1; `dim_item.unit_cost_missing` flagged |
| `dim_job` | dimension | job | Holds quote-time estimates (the job as sold) |
| `fct_labor_hours` | transaction fact | valid time entry | `labor_cost = hours × hourly_cost` |
| `fct_po_lines` | transaction fact | PO line | `days_late`, `is_on_time`, `lead_time_days`; NULL for flagged rows so averages skip them |
| `fct_invoices` | transaction fact | invoice | `due_date`, `days_to_pay`, `days_paid_after_due` |
| `fct_job_milestones` | accumulating snapshot | job | Planned and actual date per milestone; slips; current stage |
| `fct_job_financials_monthly` | periodic snapshot | job × month-end | Estimate at completion, projected margin, billed and collected |

**Slowly changing dimensions:** all Type 1, because no descriptive attribute changes in the source. If hourly cost could change, `dim_employee` would become Type 2 so historical labor cost uses historical rates.

## Estimate at completion (the "SDC Reports" equivalent)

```
blended_rate     = job labor cost to date / job labor hours to date
etc_labor_cost   = (etc eng hours + etc build hours) × blended_rate
eac_cost         = labor cost to date + etc_labor_cost + material received to date + etc material
projected_margin = contract value − eac_cost
percent_complete = eng+build hours to date / (hours to date + etc hours)
```

## Reconciliations that hold

- Fact labor hours = valid staging hours, to the cent (608,825.75 at 11 Dec 2026).
- PO data flags = answer key (18 received before order, 58 missing promised date).
- Staging row counts = ERP row counts for every table.

## What the model shows (findings worth discussing)

- **Vendor reliability:** one robot vendor is on time 11% of the time (10.9 days late on average); another is on time 82%.
- **Cash:** customers pay in about 45 days, and roughly two-thirds of invoices are paid after their due date.
- **Margin erosion:** the latest EAC shows several active jobs 6–9 points below their quoted margin.
- **Forecast optimism:** PM estimate-to-complete figures entered when a job is under a third complete predict only 85% of final hours; mid-job 93%; late 99%.
- **A hypothesis the data rejected:** late critical parts push `parts_complete` later (about 16 to 20 days of slip as the worst delay grows) but do *not* predict late shipment (40–44% on time in every group). Schedule recovery and the 10-day promise buffer absorb most part delays; late shipping is driven more by short job durations (small machines have less slack against fixed lead times).

## Questions Jon might ask

- **Why views for staging but materialized views for marts?** "Staging is cheap and should always be current, so a view. Marts are queried often by people and the assistant, so they're stored and refreshed after each load, atomically."
- **How do you handle duplicates?** "Two kinds. Technical duplicates, the same entry sent twice, are collapsed in staging by a deterministic rule: latest submission wins. Master-data duplicates, the same customer entered twice, are resolved in the dimension with an explicit match rule and survivorship rule, keeping the originals traceable."
- **Why keep invalid rows?** "So the totals can be explained. Quarantined hours are visible with reasons; dropped hours would make labor cost wrong with no trail."
- **How would you test this model?** "Reconciliations between layers, answer-key checks for every injected problem, and uniqueness and not-null tests on keys. That's Step 4, running in CI."
