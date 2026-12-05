-- =============================================================================
-- 008 Facts (Kimball): measurable events, at a stated grain, joined to the
-- dimensions by key. Every fact table answers "what happened, how much".
--
--   fct_labor_hours  grain: one VALID time entry      -> hours and labor cost
--   fct_po_lines     grain: one purchase-order line   -> spend, lead time, lateness
--   fct_invoices     grain: one invoice               -> billing and collection
--
-- Rules applied here (business rules live in marts, not staging):
--   * labor cost = hours x the employee's loaded hourly cost
--   * only valid time entries count; quarantined ones stay in staging
--   * PO lines with a data problem are kept but flagged, and excluded from
--     on-time measures (is_on_time is NULL for them, so averages skip them)
-- =============================================================================

-- --------------------------------------------------------- fct_labor_hours --
CREATE MATERIALIZED VIEW IF NOT EXISTS marts.fct_labor_hours AS
SELECT t.entry_id,
       to_char(t.work_date, 'YYYYMMDD')::int          AS date_key,
       t.work_date,
       t.employee_id,
       t.job_id,                                       -- NULL for overhead and PTO
       t.labor_code,
       CASE t.labor_code
            WHEN 'ENG-MECH'   THEN 'engineering'
            WHEN 'ENG-CTRL'   THEN 'engineering'
            WHEN 'BUILD-MECH' THEN 'build'
            WHEN 'BUILD-ELEC' THEN 'build'
            WHEN 'PM'         THEN 'project management'
            WHEN 'SERVICE'    THEN 'service'
            WHEN 'PTO'        THEN 'paid time off'
            ELSE 'overhead'
       END                                             AS labor_category,
       t.job_id IS NOT NULL                            AS is_job_time,
       t.hours,
       e.hourly_cost,
       round(t.hours * e.hourly_cost, 2)               AS labor_cost,
       t.was_corrected,
       t.source_file
FROM staging.stg_time_entries t
JOIN marts.dim_employee e ON e.employee_id = t.employee_id
WHERE t.is_valid;
CREATE UNIQUE INDEX IF NOT EXISTS fct_labor_hours_pk ON marts.fct_labor_hours (entry_id);
CREATE INDEX IF NOT EXISTS fct_labor_hours_job_idx  ON marts.fct_labor_hours (job_id);
CREATE INDEX IF NOT EXISTS fct_labor_hours_date_idx ON marts.fct_labor_hours (work_date);

-- ------------------------------------------------------------ fct_po_lines --
CREATE MATERIALIZED VIEW IF NOT EXISTS marts.fct_po_lines AS
SELECT l.po_line_id,
       l.po_id,
       p.po_number,
       p.job_id,
       p.vendor_id,
       l.item_id,
       i.category                                      AS item_category,
       i.category IN ('Robot', 'Vision System', 'PLC and HMI', 'Servo and Motion', 'Machined Parts')
                                                       AS is_critical_part,
       p.buyer_employee_id,
       to_char(p.order_date, 'YYYYMMDD')::int          AS order_date_key,
       p.order_date,
       l.promised_date,
       l.received_date,
       l.qty,
       l.unit_cost,
       round(l.qty * l.unit_cost, 2)                   AS line_value,
       l.received_date IS NOT NULL                     AS is_received,
       -- data problems, flagged rather than hidden
       (l.received_date < p.order_date)                AS flag_received_before_order,
       (l.promised_date IS NULL)                       AS flag_missing_promised_date,
       -- delivery measures: NULL when unknown or when the row has a data problem
       CASE WHEN l.received_date IS NULL OR l.promised_date IS NULL
                 OR l.received_date < p.order_date THEN NULL
            ELSE l.received_date - l.promised_date END AS days_late,
       CASE WHEN l.received_date IS NULL OR l.promised_date IS NULL
                 OR l.received_date < p.order_date THEN NULL
            ELSE l.received_date <= l.promised_date END AS is_on_time,
       CASE WHEN l.received_date IS NULL OR l.received_date < p.order_date THEN NULL
            ELSE l.received_date - p.order_date END    AS lead_time_days
FROM staging.stg_po_lines l
JOIN staging.stg_purchase_orders p ON p.po_id = l.po_id
JOIN marts.dim_item i              ON i.item_id = l.item_id;
CREATE UNIQUE INDEX IF NOT EXISTS fct_po_lines_pk ON marts.fct_po_lines (po_line_id);
CREATE INDEX IF NOT EXISTS fct_po_lines_job_idx    ON marts.fct_po_lines (job_id);
CREATE INDEX IF NOT EXISTS fct_po_lines_vendor_idx ON marts.fct_po_lines (vendor_id);

-- ------------------------------------------------------------ fct_invoices --
CREATE MATERIALIZED VIEW IF NOT EXISTS marts.fct_invoices AS
SELECT v.invoice_id,
       v.invoice_number,
       v.job_id,
       j.customer_id,
       j.master_customer_id,
       v.billing_trigger,
       to_char(v.invoice_date, 'YYYYMMDD')::int        AS invoice_date_key,
       v.invoice_date,
       v.amount,
       c.payment_terms_days,
       v.invoice_date + c.payment_terms_days           AS due_date,
       v.paid_date,
       v.paid_date IS NOT NULL                         AS is_paid,
       v.paid_date - v.invoice_date                    AS days_to_pay,
       v.paid_date - (v.invoice_date + c.payment_terms_days) AS days_paid_after_due
FROM staging.stg_invoices v
JOIN marts.dim_job j      ON j.job_id = v.job_id
JOIN marts.dim_customer c ON c.customer_id = j.customer_id;
CREATE UNIQUE INDEX IF NOT EXISTS fct_invoices_pk ON marts.fct_invoices (invoice_id);
CREATE INDEX IF NOT EXISTS fct_invoices_job_idx ON marts.fct_invoices (job_id);
