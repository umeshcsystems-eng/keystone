-- =============================================================================
-- 011 Semantic layer: the only place people and the assistant query.
--
-- MODELS are views that pre-join one fact to its dimensions, exposing friendly
-- column names. MEASURES (defined in semantic/catalog.toml, synced into
-- semantic.measure_catalog) are certified aggregate formulas over one model.
-- A question = measures + dimensions + filters, compiled to SQL by
-- semantic/query.py from the catalog only: no free-form SQL.
--
-- semantic.documents holds searchable text (measures, jobs) with pgvector
-- embeddings for semantic search.
-- =============================================================================
CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS semantic;

-- ------------------------------------------------------------------ models --
CREATE OR REPLACE VIEW semantic.labor AS
SELECT f.entry_id, f.work_date, d.year, d.quarter, d.month_start AS month,
       f.labor_category, f.labor_code, f.is_job_time, f.hours, f.labor_cost,
       e.employee_id, e.full_name AS employee_name, e.team, e.department,
       j.job_number, j.machine_type, j.customer_name, j.industry, j.pm_name
FROM marts.fct_labor_hours f
JOIN marts.dim_employee e USING (employee_id)
JOIN marts.dim_date d ON d.date_key = f.date_key
LEFT JOIN marts.dim_job j USING (job_id);

CREATE OR REPLACE VIEW semantic.purchasing AS
SELECT f.po_line_id, f.order_date, d.year, d.quarter, d.month_start AS month,
       v.vendor_name, f.item_category, f.is_critical_part,
       f.line_value, f.is_received, f.is_on_time, f.days_late, f.lead_time_days,
       j.job_number, j.machine_type, j.customer_name
FROM marts.fct_po_lines f
JOIN marts.dim_vendor v USING (vendor_id)
JOIN marts.dim_date d ON d.date_key = f.order_date_key
LEFT JOIN marts.dim_job j USING (job_id);

CREATE OR REPLACE VIEW semantic.billing AS
SELECT f.invoice_id, f.invoice_date, d.year, d.quarter, d.month_start AS month,
       f.billing_trigger, f.amount, f.is_paid, f.days_to_pay,
       (f.days_paid_after_due > 0) AS is_paid_late,
       j.job_number, j.machine_type, j.customer_name, j.industry
FROM marts.fct_invoices f
JOIN marts.dim_job j USING (job_id)
JOIN marts.dim_date d ON d.date_key = f.invoice_date_key;

CREATE OR REPLACE VIEW semantic.jobs AS
SELECT m.job_id, j.job_number, j.machine_type, j.customer_name, j.industry, j.pm_name, j.status,
       j.contract_value, extract(year FROM j.po_received_date)::int AS po_year,
       m.current_stage, m.is_shipped, m.is_on_time, m.ship_days_vs_promise,
       m.po_to_ship_days, m.design_release_slip_days, m.late_critical_lines
FROM marts.fct_job_milestones m
JOIN marts.dim_job j USING (job_id);

-- Latest monthly EAC per job. Closed jobs keep their last pre-ship forecast,
-- so portfolio margin questions should filter status = 'active'.
CREATE OR REPLACE VIEW semantic.job_financials AS
WITH latest AS (
    SELECT DISTINCT ON (job_id) * FROM marts.fct_job_financials_monthly ORDER BY job_id, period_end DESC
)
SELECT l.job_id, l.job_number, l.period_end, j.machine_type, j.customer_name, j.industry, j.pm_name, j.status,
       l.contract_value, l.eac_cost, l.quoted_cost,
       l.contract_value - l.eac_cost   AS projected_margin_amount,
       l.quoted_cost - l.eac_cost      AS margin_gap_amount,
       l.billed_to_date,
       l.contract_value - l.billed_to_date AS unbilled_amount,
       l.percent_complete
FROM latest l
JOIN marts.dim_job j USING (job_id);

-- ----------------------------------------------------------------- catalog --
CREATE TABLE IF NOT EXISTS semantic.measure_catalog (
    name            text PRIMARY KEY,
    label           text        NOT NULL,
    model           text        NOT NULL,
    description     text        NOT NULL,
    unit            text        NOT NULL,
    owner           text        NOT NULL,
    sql_expression  text        NOT NULL,
    dax             text        NOT NULL,
    dimensions      text[]      NOT NULL,
    certified       boolean     NOT NULL,
    version         integer     NOT NULL,
    synced_at       timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- search --
CREATE TABLE IF NOT EXISTS semantic.documents (
    doc_id      text PRIMARY KEY,               -- e.g. 'measure:labor_cost', 'job:J-26018'
    kind        text        NOT NULL,           -- 'measure' or 'job'
    ref         text        NOT NULL,           -- measure name or job number
    title       text        NOT NULL,
    body        text        NOT NULL,
    embedder    text        NOT NULL,           -- which model produced the vector
    embedding   vector(384) NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS documents_embedding_hnsw ON semantic.documents
    USING hnsw (embedding vector_cosine_ops);
