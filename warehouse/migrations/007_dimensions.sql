-- =============================================================================
-- 007 Dimensions (Kimball): the "who, what, where, when" that facts are
-- sliced by. marts is the layer people and the assistant query.
--
--   dim_date      calendar, workdays and company holidays (static table)
--   dim_customer  customers, with duplicate records mapped to one master
--   dim_employee  employees, team, department, loaded hourly cost
--   dim_job       one row per job (machine) with its quote-time estimates
--   dim_vendor    suppliers
--   dim_item      purchasable parts
--
-- Dimensions other than dim_date are MATERIALIZED VIEWS: stored results that
-- `python -m loaders build` refreshes after each load. Queries stay fast and
-- every mart reflects the same moment.
--
-- Slowly changing dimensions: all dimensions here are Type 1 (overwrite),
-- because none of their descriptive attributes change in the source. If an
-- employee's hourly cost could change, dim_employee would become Type 2
-- (a row per version with valid_from / valid_to) so historical labor cost
-- stays correct.
-- =============================================================================
CREATE SCHEMA IF NOT EXISTS marts;

-- ---------------------------------------------------------------- dim_date --
CREATE TABLE IF NOT EXISTS marts.dim_date AS
WITH days AS (SELECT generate_series(DATE '2023-01-01', DATE '2028-12-31', INTERVAL '1 day')::date AS d)
SELECT to_char(d, 'YYYYMMDD')::int                         AS date_key,
       d                                                   AS date,
       extract(year FROM d)::int                           AS year,
       extract(quarter FROM d)::int                        AS quarter,
       extract(month FROM d)::int                          AS month,
       to_char(d, 'Mon')                                   AS month_name,
       date_trunc('month', d)::date                        AS month_start,
       (date_trunc('month', d) + INTERVAL '1 month - 1 day')::date AS month_end,
       extract(isodow FROM d)::int                         AS iso_day_of_week,  -- 1 = Monday
       to_char(d, 'Dy')                                    AS day_name,
       extract(isodow FROM d) IN (6, 7)                    AS is_weekend,
       ( (extract(month FROM d) = 1  AND extract(day FROM d) = 1)                                  -- New Year
      OR (extract(month FROM d) = 7  AND extract(day FROM d) = 4)                                  -- July 4
      OR (extract(month FROM d) = 12 AND extract(day FROM d) IN (24, 25))                          -- Christmas
      OR (extract(month FROM d) = 5  AND extract(isodow FROM d) = 1 AND extract(day FROM d) > 24)  -- Memorial Day
      OR (extract(month FROM d) = 9  AND extract(isodow FROM d) = 1 AND extract(day FROM d) <= 7)  -- Labor Day
      OR (extract(month FROM d) = 11 AND extract(isodow FROM d) = 4 AND extract(day FROM d) BETWEEN 22 AND 28) -- Thanksgiving
       )                                                   AS is_holiday
FROM days;
ALTER TABLE marts.dim_date ADD PRIMARY KEY (date_key);
ALTER TABLE marts.dim_date ADD COLUMN is_workday boolean;
UPDATE marts.dim_date SET is_workday = NOT is_weekend AND NOT is_holiday;
CREATE UNIQUE INDEX IF NOT EXISTS dim_date_date_uq ON marts.dim_date (date);

-- ------------------------------------------------------------ dim_customer --
-- Duplicate detection: same name (case- and whitespace-insensitive) AND same
-- state. Survivorship rule: the oldest record (lowest customer_id) is the
-- master. Facts keep the original customer_id; reports group by master.
CREATE MATERIALIZED VIEW IF NOT EXISTS marts.dim_customer AS
WITH c AS (
    SELECT *, lower(regexp_replace(customer_name, '\s+', ' ', 'g')) || '|' || coalesce(state, '') AS match_key
    FROM staging.stg_customers
)
SELECT customer_id,
       customer_name,
       industry,
       state,
       payment_terms_days,
       min(customer_id)               OVER w                    AS master_customer_id,
       first_value(customer_name)     OVER (PARTITION BY match_key ORDER BY customer_id) AS master_customer_name,
       customer_id <> min(customer_id) OVER w                   AS is_duplicate_record,
       count(*)                       OVER w > 1                AS has_duplicates,
       created_at
FROM c
WINDOW w AS (PARTITION BY match_key);
CREATE UNIQUE INDEX IF NOT EXISTS dim_customer_pk ON marts.dim_customer (customer_id);

-- ------------------------------------------------------------ dim_employee --
CREATE MATERIALIZED VIEW IF NOT EXISTS marts.dim_employee AS
SELECT employee_id, full_name, team, department, hourly_cost,
       hire_date, termination_date, is_active
FROM staging.stg_employees;
CREATE UNIQUE INDEX IF NOT EXISTS dim_employee_pk ON marts.dim_employee (employee_id);

-- ----------------------------------------------------------------- dim_job --
-- One row per job. Quote-time estimates live here because they describe the
-- job as sold; actuals come from facts. Comparing the two is the core of
-- estimate-at-completion reporting (Step 3.5).
CREATE MATERIALIZED VIEW IF NOT EXISTS marts.dim_job AS
SELECT j.job_id,
       j.job_number,
       j.description,
       j.machine_type,
       j.customer_id,
       c.master_customer_id,
       c.master_customer_name                          AS customer_name,
       c.industry,
       j.pm_employee_id,
       pm.full_name                                    AS pm_name,
       j.contract_value,
       q.quote_number,
       q.quote_date,
       q.est_eng_hours,
       q.est_build_hours,
       q.est_pm_hours,
       q.est_eng_hours + q.est_build_hours + q.est_pm_hours AS est_labor_hours,
       q.est_material_cost,
       j.status,
       j.po_received_date,
       j.promised_ship_date,
       j.actual_ship_date
FROM staging.stg_jobs j
LEFT JOIN staging.stg_quotes q    ON q.quote_id = j.quote_id
LEFT JOIN marts.dim_customer c    ON c.customer_id = j.customer_id
LEFT JOIN staging.stg_employees pm ON pm.employee_id = j.pm_employee_id;
CREATE UNIQUE INDEX IF NOT EXISTS dim_job_pk ON marts.dim_job (job_id);
CREATE UNIQUE INDEX IF NOT EXISTS dim_job_number_uq ON marts.dim_job (job_number);

-- -------------------------------------------------------------- dim_vendor --
CREATE MATERIALIZED VIEW IF NOT EXISTS marts.dim_vendor AS
SELECT vendor_id, vendor_name, category, payment_terms_days
FROM staging.stg_vendors;
CREATE UNIQUE INDEX IF NOT EXISTS dim_vendor_pk ON marts.dim_vendor (vendor_id);

-- ---------------------------------------------------------------- dim_item --
CREATE MATERIALIZED VIEW IF NOT EXISTS marts.dim_item AS
SELECT i.item_id, i.part_number, i.description, i.category,
       i.unit_cost,
       i.unit_cost IS NULL                             AS unit_cost_missing,
       i.preferred_vendor_id,
       v.vendor_name                                   AS preferred_vendor_name
FROM staging.stg_items i
LEFT JOIN staging.stg_vendors v ON v.vendor_id = i.preferred_vendor_id;
CREATE UNIQUE INDEX IF NOT EXISTS dim_item_pk ON marts.dim_item (item_id);
