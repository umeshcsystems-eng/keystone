-- =============================================================================
-- Source system: the fictional company's ERP (Enterprise Resource Planning).
-- This is the system the warehouse will copy from every hour. It is typed
-- and has keys, like a real ERP, but its *content* has real-world problems.
-- Every table carries updated_at so the warehouse can copy only what changed.
-- =============================================================================
CREATE SCHEMA IF NOT EXISTS erp;
CREATE SCHEMA IF NOT EXISTS sim;   -- simulator bookkeeping, not part of the "ERP"

CREATE TABLE IF NOT EXISTS sim.state (
    key   text PRIMARY KEY,
    value text NOT NULL
);

CREATE TABLE IF NOT EXISTS erp.customers (
    customer_id         integer PRIMARY KEY,
    name                text NOT NULL,
    industry            text NOT NULL,
    state               char(2),
    payment_terms_days  integer NOT NULL,
    created_at          timestamp NOT NULL,
    updated_at          timestamp NOT NULL
);

CREATE TABLE IF NOT EXISTS erp.employees (
    employee_id         text PRIMARY KEY,
    full_name           text NOT NULL,
    team                text NOT NULL,
    department          text NOT NULL,
    hourly_cost         numeric(8,2) NOT NULL,
    hire_date           date NOT NULL,
    termination_date    date,
    is_active           boolean NOT NULL,
    updated_at          timestamp NOT NULL
);

CREATE TABLE IF NOT EXISTS erp.vendors (
    vendor_id           integer PRIMARY KEY,
    name                text NOT NULL,
    category            text NOT NULL,
    payment_terms_days  integer NOT NULL,
    updated_at          timestamp NOT NULL
);

CREATE TABLE IF NOT EXISTS erp.items (
    item_id             integer PRIMARY KEY,
    part_number         text NOT NULL UNIQUE,
    description         text NOT NULL,
    category            text NOT NULL,
    unit_cost           numeric(12,2),                 -- sometimes missing (real-world mess)
    preferred_vendor_id integer REFERENCES erp.vendors,
    updated_at          timestamp NOT NULL
);

CREATE TABLE IF NOT EXISTS erp.quotes (
    quote_id            integer PRIMARY KEY,
    quote_number        text NOT NULL UNIQUE,
    customer_id         integer NOT NULL REFERENCES erp.customers,
    machine_type        text NOT NULL,
    quoted_price        numeric(12,2) NOT NULL,
    est_eng_hours       integer NOT NULL,
    est_build_hours     integer NOT NULL,
    est_pm_hours        integer NOT NULL,
    est_material_cost   numeric(12,2) NOT NULL,
    status              text NOT NULL CHECK (status IN ('open', 'won', 'lost')),
    quote_date          date NOT NULL,
    decision_date       date,
    sales_rep_id        text REFERENCES erp.employees,
    updated_at          timestamp NOT NULL
);

CREATE TABLE IF NOT EXISTS erp.jobs (
    job_id              integer PRIMARY KEY,
    job_number          text NOT NULL UNIQUE,
    quote_id            integer REFERENCES erp.quotes,
    customer_id         integer NOT NULL REFERENCES erp.customers,
    machine_type        text NOT NULL,
    description         text NOT NULL,
    contract_value      numeric(12,2) NOT NULL,
    pm_employee_id      text REFERENCES erp.employees,
    status              text NOT NULL CHECK (status IN ('active', 'shipped', 'closed')),
    po_received_date    date NOT NULL,
    promised_ship_date  date NOT NULL,
    actual_ship_date    date,
    created_at          timestamp NOT NULL,
    updated_at          timestamp NOT NULL
);

CREATE TABLE IF NOT EXISTS erp.job_milestones (
    job_id              integer NOT NULL REFERENCES erp.jobs,
    milestone           text NOT NULL,
    seq                 integer NOT NULL,
    planned_date        date NOT NULL,
    actual_date         date,
    updated_at          timestamp NOT NULL,
    PRIMARY KEY (job_id, milestone)
);

CREATE TABLE IF NOT EXISTS erp.bom_lines (
    bom_line_id         integer PRIMARY KEY,
    job_id              integer NOT NULL REFERENCES erp.jobs,
    item_id             integer NOT NULL REFERENCES erp.items,
    qty                 integer NOT NULL,
    created_at          timestamp NOT NULL,
    updated_at          timestamp NOT NULL
);

CREATE TABLE IF NOT EXISTS erp.purchase_orders (
    po_id               integer PRIMARY KEY,
    po_number           text NOT NULL UNIQUE,
    vendor_id           integer NOT NULL REFERENCES erp.vendors,
    job_id              integer REFERENCES erp.jobs,
    buyer_employee_id   text REFERENCES erp.employees,
    order_date          date NOT NULL,
    status              text NOT NULL CHECK (status IN ('open', 'partial', 'received')),
    updated_at          timestamp NOT NULL
);

CREATE TABLE IF NOT EXISTS erp.po_lines (
    po_line_id          integer PRIMARY KEY,
    po_id               integer NOT NULL REFERENCES erp.purchase_orders,
    item_id             integer NOT NULL REFERENCES erp.items,
    qty                 integer NOT NULL,
    unit_cost           numeric(12,2) NOT NULL,
    promised_date       date,                          -- sometimes missing
    received_date       date,
    qty_received        integer NOT NULL DEFAULT 0,
    updated_at          timestamp NOT NULL
);

CREATE TABLE IF NOT EXISTS erp.invoices (
    invoice_id          integer PRIMARY KEY,
    invoice_number      text NOT NULL UNIQUE,
    job_id              integer NOT NULL REFERENCES erp.jobs,
    billing_trigger     text NOT NULL,
    invoice_date        date NOT NULL,
    amount              numeric(12,2) NOT NULL,
    paid_date           date,
    updated_at          timestamp NOT NULL
);

-- Monthly estimate-to-complete entered by each job's project manager.
CREATE TABLE IF NOT EXISTS erp.job_forecasts (
    job_id              integer NOT NULL REFERENCES erp.jobs,
    period_end          date NOT NULL,
    etc_eng_hours       numeric(10,1) NOT NULL,
    etc_build_hours     numeric(10,1) NOT NULL,
    etc_material_cost   numeric(12,2) NOT NULL,
    entered_by          text REFERENCES erp.employees,
    entered_at          timestamp NOT NULL,
    updated_at          timestamp NOT NULL,
    PRIMARY KEY (job_id, period_end)
);

-- Incremental extraction reads "WHERE updated_at > last watermark": index it.
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['customers','employees','vendors','items','quotes','jobs','job_milestones',
                           'bom_lines','purchase_orders','po_lines','invoices','job_forecasts'] LOOP
    EXECUTE format('CREATE INDEX IF NOT EXISTS %I ON erp.%I (updated_at)', t || '_updated_at_idx', t);
  END LOOP;
END $$;
