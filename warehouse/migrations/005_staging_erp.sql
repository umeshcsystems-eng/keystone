-- =============================================================================
-- 005 Staging (ERP): one typed, current row per source row.
--
-- raw keeps every version of every row as text. Each staging view:
--   1. picks the LATEST version per primary key (DISTINCT ON ... ORDER BY updated_at DESC)
--   2. casts every column to its real type (integer, numeric, date, timestamp, boolean)
--   3. trims stray whitespace from text
-- Staging fixes FORMAT only. It never changes meaning: a missing value stays
-- missing, a duplicate customer stays two customers. Business rules (which
-- record wins, what counts as late) belong to the marts in later steps.
-- Views are cheap to change: fix a rule, re-run, nothing has to be re-extracted.
-- =============================================================================
CREATE SCHEMA IF NOT EXISTS staging;

CREATE OR REPLACE VIEW staging.stg_customers AS
SELECT customer_id::int                      AS customer_id,
       trim(name)                            AS customer_name,
       trim(industry)                        AS industry,
       trim(state)                           AS state,
       payment_terms_days::int               AS payment_terms_days,
       created_at::timestamp                 AS created_at,
       updated_at::timestamp                 AS updated_at
FROM (SELECT DISTINCT ON (customer_id) * FROM raw.erp_customers
      ORDER BY customer_id, updated_at::timestamp DESC) latest;

CREATE OR REPLACE VIEW staging.stg_employees AS
SELECT trim(employee_id)                     AS employee_id,
       trim(full_name)                       AS full_name,
       trim(team)                            AS team,
       trim(department)                      AS department,
       hourly_cost::numeric(8,2)             AS hourly_cost,
       hire_date::date                       AS hire_date,
       termination_date::date                AS termination_date,
       is_active::boolean                    AS is_active,
       updated_at::timestamp                 AS updated_at
FROM (SELECT DISTINCT ON (employee_id) * FROM raw.erp_employees
      ORDER BY employee_id, updated_at::timestamp DESC) latest;

CREATE OR REPLACE VIEW staging.stg_vendors AS
SELECT vendor_id::int                        AS vendor_id,
       trim(name)                            AS vendor_name,
       trim(category)                        AS category,
       payment_terms_days::int               AS payment_terms_days,
       updated_at::timestamp                 AS updated_at
FROM (SELECT DISTINCT ON (vendor_id) * FROM raw.erp_vendors
      ORDER BY vendor_id, updated_at::timestamp DESC) latest;

CREATE OR REPLACE VIEW staging.stg_items AS
SELECT item_id::int                          AS item_id,
       trim(part_number)                     AS part_number,
       trim(description)                     AS description,
       trim(category)                        AS category,
       unit_cost::numeric(12,2)              AS unit_cost,
       preferred_vendor_id::int              AS preferred_vendor_id,
       updated_at::timestamp                 AS updated_at
FROM (SELECT DISTINCT ON (item_id) * FROM raw.erp_items
      ORDER BY item_id, updated_at::timestamp DESC) latest;

CREATE OR REPLACE VIEW staging.stg_quotes AS
SELECT quote_id::int                         AS quote_id,
       trim(quote_number)                    AS quote_number,
       customer_id::int                      AS customer_id,
       trim(machine_type)                    AS machine_type,
       quoted_price::numeric(12,2)           AS quoted_price,
       est_eng_hours::int                    AS est_eng_hours,
       est_build_hours::int                  AS est_build_hours,
       est_pm_hours::int                     AS est_pm_hours,
       est_material_cost::numeric(12,2)      AS est_material_cost,
       trim(status)                          AS status,
       quote_date::date                      AS quote_date,
       decision_date::date                   AS decision_date,
       trim(sales_rep_id)                    AS sales_rep_id,
       updated_at::timestamp                 AS updated_at
FROM (SELECT DISTINCT ON (quote_id) * FROM raw.erp_quotes
      ORDER BY quote_id, updated_at::timestamp DESC) latest;

CREATE OR REPLACE VIEW staging.stg_jobs AS
SELECT job_id::int                           AS job_id,
       upper(trim(job_number))               AS job_number,
       quote_id::int                         AS quote_id,
       customer_id::int                      AS customer_id,
       trim(machine_type)                    AS machine_type,
       trim(description)                     AS description,
       contract_value::numeric(12,2)         AS contract_value,
       trim(pm_employee_id)                  AS pm_employee_id,
       trim(status)                          AS status,
       po_received_date::date                AS po_received_date,
       promised_ship_date::date              AS promised_ship_date,
       actual_ship_date::date                AS actual_ship_date,
       created_at::timestamp                 AS created_at,
       updated_at::timestamp                 AS updated_at
FROM (SELECT DISTINCT ON (job_id) * FROM raw.erp_jobs
      ORDER BY job_id, updated_at::timestamp DESC) latest;

CREATE OR REPLACE VIEW staging.stg_job_milestones AS
SELECT job_id::int                           AS job_id,
       trim(milestone)                       AS milestone,
       seq::int                              AS seq,
       planned_date::date                    AS planned_date,
       actual_date::date                     AS actual_date,
       updated_at::timestamp                 AS updated_at
FROM (SELECT DISTINCT ON (job_id, milestone) * FROM raw.erp_job_milestones
      ORDER BY job_id, milestone, updated_at::timestamp DESC) latest;

CREATE OR REPLACE VIEW staging.stg_bom_lines AS
SELECT bom_line_id::int                      AS bom_line_id,
       job_id::int                           AS job_id,
       item_id::int                          AS item_id,
       qty::int                              AS qty,
       created_at::timestamp                 AS created_at,
       updated_at::timestamp                 AS updated_at
FROM (SELECT DISTINCT ON (bom_line_id) * FROM raw.erp_bom_lines
      ORDER BY bom_line_id, updated_at::timestamp DESC) latest;

CREATE OR REPLACE VIEW staging.stg_purchase_orders AS
SELECT po_id::int                            AS po_id,
       trim(po_number)                       AS po_number,
       vendor_id::int                        AS vendor_id,
       job_id::int                           AS job_id,
       trim(buyer_employee_id)               AS buyer_employee_id,
       order_date::date                      AS order_date,
       trim(status)                          AS status,
       updated_at::timestamp                 AS updated_at
FROM (SELECT DISTINCT ON (po_id) * FROM raw.erp_purchase_orders
      ORDER BY po_id, updated_at::timestamp DESC) latest;

CREATE OR REPLACE VIEW staging.stg_po_lines AS
SELECT po_line_id::int                       AS po_line_id,
       po_id::int                            AS po_id,
       item_id::int                          AS item_id,
       qty::int                              AS qty,
       unit_cost::numeric(12,2)              AS unit_cost,
       promised_date::date                   AS promised_date,
       received_date::date                   AS received_date,
       qty_received::int                     AS qty_received,
       updated_at::timestamp                 AS updated_at
FROM (SELECT DISTINCT ON (po_line_id) * FROM raw.erp_po_lines
      ORDER BY po_line_id, updated_at::timestamp DESC) latest;

CREATE OR REPLACE VIEW staging.stg_invoices AS
SELECT invoice_id::int                       AS invoice_id,
       trim(invoice_number)                  AS invoice_number,
       job_id::int                           AS job_id,
       trim(billing_trigger)                 AS billing_trigger,
       invoice_date::date                    AS invoice_date,
       amount::numeric(12,2)                 AS amount,
       paid_date::date                       AS paid_date,
       updated_at::timestamp                 AS updated_at
FROM (SELECT DISTINCT ON (invoice_id) * FROM raw.erp_invoices
      ORDER BY invoice_id, updated_at::timestamp DESC) latest;

CREATE OR REPLACE VIEW staging.stg_job_forecasts AS
SELECT job_id::int                           AS job_id,
       period_end::date                      AS period_end,
       etc_eng_hours::numeric(10,1)          AS etc_eng_hours,
       etc_build_hours::numeric(10,1)        AS etc_build_hours,
       etc_material_cost::numeric(12,2)      AS etc_material_cost,
       trim(entered_by)                      AS entered_by,
       entered_at::timestamp                 AS entered_at,
       updated_at::timestamp                 AS updated_at
FROM (SELECT DISTINCT ON (job_id, period_end) * FROM raw.erp_job_forecasts
      ORDER BY job_id, period_end, updated_at::timestamp DESC) latest;
