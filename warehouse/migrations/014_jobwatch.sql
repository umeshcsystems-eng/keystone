-- =============================================================================
-- Step 8.2: Job Watch's window into the warehouse.
--
-- The agent gets the same protection as the assistant, and a little less access:
--   * its own role, job_watch: jobs, hours, parts and forecasts; no people detail
--   * its own user, jobwatch, so every call it makes is traceable to it
--   * a new audited channel ('agent') and action ('investigate')
--   * four views in the semantic schema; its tools read only these, as
--     keystone_reader, inside READ ONLY transactions
-- =============================================================================

ALTER TABLE access.audit_log DROP CONSTRAINT audit_log_channel_check;
ALTER TABLE access.audit_log ADD CONSTRAINT audit_log_channel_check
    CHECK (channel IN ('cli', 'mcp', 'assistant', 'eval', 'web', 'agent'));
ALTER TABLE access.audit_log DROP CONSTRAINT audit_log_action_check;
ALTER TABLE access.audit_log ADD CONSTRAINT audit_log_action_check
    CHECK (action IN ('query', 'search', 'describe', 'list', 'investigate'));

INSERT INTO access.roles (role, description, sees_people) VALUES
    ('job_watch', 'Job Watch agent: schedules, hours, parts and forecasts of jobs; no people detail', false);
INSERT INTO access.role_models (role, model) VALUES
    ('job_watch', 'jobs'), ('job_watch', 'labor'), ('job_watch', 'purchasing'), ('job_watch', 'job_financials');
INSERT INTO access.users (user_id, display_name, role, active) VALUES
    ('jobwatch', 'Job Watch (agent)', 'job_watch', true);

-- One row per job: the plan, what has happened so far, and what was quoted.
CREATE OR REPLACE VIEW semantic.jw_schedule AS
SELECT j.job_number, j.machine_type, j.customer_name, j.pm_name, j.status, j.contract_value,
       j.po_received_date, j.promised_ship_date, j.actual_ship_date,
       j.est_eng_hours, j.est_build_hours, j.est_pm_hours, j.est_material_cost,
       m.current_stage,
       m.kickoff_planned, m.kickoff_actual, m.design_release_planned, m.design_release_actual,
       m.build_start_planned, m.build_start_actual, m.parts_complete_planned, m.parts_complete_actual,
       m.runoff_planned, m.runoff_actual, m.fat_planned, m.fat_actual, m.ship_planned, m.ship_actual
FROM marts.dim_job j
JOIN marts.fct_job_milestones m USING (job_id);

-- One row per PO line, with the vendor's name (for vendor track records).
CREATE OR REPLACE VIEW semantic.jw_po_lines AS
SELECT j.job_number, f.po_number, v.vendor_name, f.item_category, f.is_critical_part,
       f.order_date, f.promised_date, f.received_date, f.is_received, f.days_late, f.line_value
FROM marts.fct_po_lines f
JOIN marts.dim_vendor v USING (vendor_id)
LEFT JOIN marts.dim_job j USING (job_id);

-- Job hours per day and labor category. No employee columns: the agent doesn't need them.
CREATE OR REPLACE VIEW semantic.jw_hours AS
SELECT j.job_number, f.labor_category, f.work_date, sum(f.hours) AS hours, sum(f.labor_cost) AS labor_cost
FROM marts.fct_labor_hours f
JOIN marts.dim_job j USING (job_id)
WHERE f.is_job_time
GROUP BY j.job_number, f.labor_category, f.work_date;

-- Every monthly estimate-at-completion, not just the latest (the trend is the signal).
CREATE OR REPLACE VIEW semantic.jw_forecasts AS
SELECT j.job_number, j.machine_type, j.pm_name, f.period_end, f.percent_complete,
       f.contract_value, f.quoted_cost, f.eac_cost,
       f.quoted_eng_build_hours, f.eac_eng_build_hours, f.eng_build_hours_to_date,
       f.material_cost_to_date, f.etc_material_cost, f.projected_margin_pct, f.quoted_margin_pct
FROM marts.fct_job_financials_monthly f
JOIN marts.dim_job j USING (job_id);

GRANT SELECT ON semantic.jw_schedule, semantic.jw_po_lines, semantic.jw_hours, semantic.jw_forecasts
    TO keystone_reader;
