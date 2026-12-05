-- =============================================================================
-- 004 Raw ERP tables: declared here so a brand-new warehouse has them before
-- the first load (staging views in 005 depend on them). The ERP loader creates
-- the same tables if missing and adds new source columns automatically, so
-- this file and the loader always agree. Every column is text: raw stores
-- exactly what the source said; staging assigns types.
-- =============================================================================

CREATE TABLE IF NOT EXISTS raw.erp_vendors (
    vendor_id           text,
    name                text,
    category            text,
    payment_terms_days  text,
    updated_at          text,
    _run_id             bigint      NOT NULL,
    _extracted_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS erp_vendors_version_uq ON raw.erp_vendors (vendor_id, updated_at);

CREATE TABLE IF NOT EXISTS raw.erp_customers (
    customer_id         text,
    name                text,
    industry            text,
    state               text,
    payment_terms_days  text,
    created_at          text,
    updated_at          text,
    _run_id             bigint      NOT NULL,
    _extracted_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS erp_customers_version_uq ON raw.erp_customers (customer_id, updated_at);

CREATE TABLE IF NOT EXISTS raw.erp_employees (
    employee_id         text,
    full_name           text,
    team                text,
    department          text,
    hourly_cost         text,
    hire_date           text,
    termination_date    text,
    is_active           text,
    updated_at          text,
    _run_id             bigint      NOT NULL,
    _extracted_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS erp_employees_version_uq ON raw.erp_employees (employee_id, updated_at);

CREATE TABLE IF NOT EXISTS raw.erp_items (
    item_id             text,
    part_number         text,
    description         text,
    category            text,
    unit_cost           text,
    preferred_vendor_id text,
    updated_at          text,
    _run_id             bigint      NOT NULL,
    _extracted_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS erp_items_version_uq ON raw.erp_items (item_id, updated_at);

CREATE TABLE IF NOT EXISTS raw.erp_quotes (
    quote_id            text,
    quote_number        text,
    customer_id         text,
    machine_type        text,
    quoted_price        text,
    est_eng_hours       text,
    est_build_hours     text,
    est_pm_hours        text,
    est_material_cost   text,
    status              text,
    quote_date          text,
    decision_date       text,
    sales_rep_id        text,
    updated_at          text,
    _run_id             bigint      NOT NULL,
    _extracted_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS erp_quotes_version_uq ON raw.erp_quotes (quote_id, updated_at);

CREATE TABLE IF NOT EXISTS raw.erp_jobs (
    job_id              text,
    job_number          text,
    quote_id            text,
    customer_id         text,
    machine_type        text,
    description         text,
    contract_value      text,
    pm_employee_id      text,
    status              text,
    po_received_date    text,
    promised_ship_date  text,
    actual_ship_date    text,
    created_at          text,
    updated_at          text,
    _run_id             bigint      NOT NULL,
    _extracted_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS erp_jobs_version_uq ON raw.erp_jobs (job_id, updated_at);

CREATE TABLE IF NOT EXISTS raw.erp_job_milestones (
    job_id              text,
    milestone           text,
    seq                 text,
    planned_date        text,
    actual_date         text,
    updated_at          text,
    _run_id             bigint      NOT NULL,
    _extracted_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS erp_job_milestones_version_uq ON raw.erp_job_milestones (job_id, milestone, updated_at);

CREATE TABLE IF NOT EXISTS raw.erp_bom_lines (
    bom_line_id         text,
    job_id              text,
    item_id             text,
    qty                 text,
    created_at          text,
    updated_at          text,
    _run_id             bigint      NOT NULL,
    _extracted_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS erp_bom_lines_version_uq ON raw.erp_bom_lines (bom_line_id, updated_at);

CREATE TABLE IF NOT EXISTS raw.erp_purchase_orders (
    po_id               text,
    po_number           text,
    vendor_id           text,
    job_id              text,
    buyer_employee_id   text,
    order_date          text,
    status              text,
    updated_at          text,
    _run_id             bigint      NOT NULL,
    _extracted_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS erp_purchase_orders_version_uq ON raw.erp_purchase_orders (po_id, updated_at);

CREATE TABLE IF NOT EXISTS raw.erp_po_lines (
    po_line_id          text,
    po_id               text,
    item_id             text,
    qty                 text,
    unit_cost           text,
    promised_date       text,
    received_date       text,
    qty_received        text,
    updated_at          text,
    _run_id             bigint      NOT NULL,
    _extracted_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS erp_po_lines_version_uq ON raw.erp_po_lines (po_line_id, updated_at);

CREATE TABLE IF NOT EXISTS raw.erp_invoices (
    invoice_id          text,
    invoice_number      text,
    job_id              text,
    billing_trigger     text,
    invoice_date        text,
    amount              text,
    paid_date           text,
    updated_at          text,
    _run_id             bigint      NOT NULL,
    _extracted_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS erp_invoices_version_uq ON raw.erp_invoices (invoice_id, updated_at);

CREATE TABLE IF NOT EXISTS raw.erp_job_forecasts (
    job_id              text,
    period_end          text,
    etc_eng_hours       text,
    etc_build_hours     text,
    etc_material_cost   text,
    entered_by          text,
    entered_at          text,
    updated_at          text,
    _run_id             bigint      NOT NULL,
    _extracted_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS erp_job_forecasts_version_uq ON raw.erp_job_forecasts (job_id, period_end, updated_at);
