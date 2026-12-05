-- =============================================================================
-- 009 Snapshots: the two other Kimball fact-table types.
--
--   fct_job_milestones         ACCUMULATING snapshot: one row per job, one
--                              column per milestone. The row fills in as the
--                              job moves through its lifecycle, so "where do
--                              schedules slip?" is a single-table query.
--
--   fct_job_financials_monthly PERIODIC snapshot: one row per job per month-end
--                              (each month the PM entered estimate-to-complete).
--                              Actuals to date + estimate to complete =
--                              estimate at completion (EAC): the monthly
--                              profitability report.
-- =============================================================================

-- ------------------------------------------------------ fct_job_milestones --
CREATE MATERIALIZED VIEW IF NOT EXISTS marts.fct_job_milestones AS
WITH ms AS (
    SELECT job_id,
           max(planned_date) FILTER (WHERE milestone = 'kickoff')         AS kickoff_planned,
           max(actual_date)  FILTER (WHERE milestone = 'kickoff')         AS kickoff_actual,
           max(planned_date) FILTER (WHERE milestone = 'design_release')  AS design_release_planned,
           max(actual_date)  FILTER (WHERE milestone = 'design_release')  AS design_release_actual,
           max(planned_date) FILTER (WHERE milestone = 'build_start')     AS build_start_planned,
           max(actual_date)  FILTER (WHERE milestone = 'build_start')     AS build_start_actual,
           max(planned_date) FILTER (WHERE milestone = 'parts_complete')  AS parts_complete_planned,
           max(actual_date)  FILTER (WHERE milestone = 'parts_complete')  AS parts_complete_actual,
           max(planned_date) FILTER (WHERE milestone = 'internal_runoff') AS runoff_planned,
           max(actual_date)  FILTER (WHERE milestone = 'internal_runoff') AS runoff_actual,
           max(planned_date) FILTER (WHERE milestone = 'fat')             AS fat_planned,
           max(actual_date)  FILTER (WHERE milestone = 'fat')             AS fat_actual,
           max(planned_date) FILTER (WHERE milestone = 'ship')            AS ship_planned,
           max(actual_date)  FILTER (WHERE milestone = 'ship')            AS ship_actual,
           max(planned_date) FILTER (WHERE milestone = 'sat')             AS sat_planned,
           max(actual_date)  FILTER (WHERE milestone = 'sat')             AS sat_actual,
           (array_agg(milestone ORDER BY seq DESC) FILTER (WHERE actual_date IS NOT NULL))[1]
                                                                          AS current_milestone
    FROM staging.stg_job_milestones
    GROUP BY job_id
),
parts AS (       -- the purchasing side of the schedule: critical parts and their lateness
    SELECT job_id,
           max(received_date) FILTER (WHERE is_critical_part)                    AS last_critical_part_received,
           count(*) FILTER (WHERE is_critical_part AND days_late > 0)            AS late_critical_lines,
           max(days_late) FILTER (WHERE is_critical_part)                        AS worst_critical_days_late
    FROM marts.fct_po_lines
    GROUP BY job_id
)
SELECT j.job_id,
       j.job_number,
       j.machine_type,
       j.po_received_date,
       ms.kickoff_planned, ms.kickoff_actual,
       ms.design_release_planned, ms.design_release_actual,
       ms.build_start_planned, ms.build_start_actual,
       ms.parts_complete_planned, ms.parts_complete_actual,
       ms.runoff_planned, ms.runoff_actual,
       ms.fat_planned, ms.fat_actual,
       ms.ship_planned, ms.ship_actual,
       ms.sat_planned, ms.sat_actual,
       j.promised_ship_date,
       coalesce(ms.current_milestone, 'not started')                    AS current_stage,
       ms.ship_actual IS NOT NULL                                       AS is_shipped,
       ms.ship_actual - j.promised_ship_date                            AS ship_days_vs_promise,
       CASE WHEN ms.ship_actual IS NULL THEN NULL
            ELSE ms.ship_actual <= j.promised_ship_date END             AS is_on_time,
       ms.design_release_actual - ms.design_release_planned             AS design_release_slip_days,
       ms.parts_complete_actual - ms.parts_complete_planned             AS parts_complete_slip_days,
       ms.design_release_actual - ms.kickoff_actual                     AS design_days,
       ms.runoff_actual - ms.build_start_actual                         AS build_days,
       ms.ship_actual - j.po_received_date                              AS po_to_ship_days,
       p.last_critical_part_received,
       coalesce(p.late_critical_lines, 0)                               AS late_critical_lines,
       p.worst_critical_days_late
FROM marts.dim_job j
JOIN ms ON ms.job_id = j.job_id
LEFT JOIN parts p ON p.job_id = j.job_id;
CREATE UNIQUE INDEX IF NOT EXISTS fct_job_milestones_pk ON marts.fct_job_milestones (job_id);

-- ---------------------------------------------- fct_job_financials_monthly --
-- Definitions (also documented in the measure catalog in Step 5):
--   blended_rate        = job labor cost to date / job labor hours to date
--                         (company average job rate before any hours exist)
--   etc_labor_cost      = (etc_eng_hours + etc_build_hours) x blended_rate
--   eac_cost            = labor cost to date + etc_labor_cost
--                         + material received to date + etc_material_cost
--   projected_margin    = contract_value - eac_cost
--   quoted_cost         = est_material_cost + est_labor_hours x company average rate
--   percent_complete    = eng+build hours to date / (eng+build hours to date + etc hours)
CREATE MATERIALIZED VIEW IF NOT EXISTS marts.fct_job_financials_monthly AS
WITH company_rate AS (
    SELECT sum(labor_cost) / nullif(sum(hours), 0) AS rate FROM marts.fct_labor_hours WHERE is_job_time
),
snap AS (
    SELECT f.job_id, f.period_end, f.etc_eng_hours, f.etc_build_hours, f.etc_material_cost, f.entered_by,
           lab.eng_hours, lab.build_hours, lab.all_hours, lab.labor_cost,
           mat.material_cost, inv.billed, inv.collected
    FROM staging.stg_job_forecasts f
    CROSS JOIN LATERAL (
        SELECT coalesce(sum(hours) FILTER (WHERE labor_category = 'engineering'), 0) AS eng_hours,
               coalesce(sum(hours) FILTER (WHERE labor_category = 'build'), 0)       AS build_hours,
               coalesce(sum(hours), 0)                                              AS all_hours,
               coalesce(sum(labor_cost), 0)                                         AS labor_cost
        FROM marts.fct_labor_hours l
        WHERE l.job_id = f.job_id AND l.work_date <= f.period_end) lab
    CROSS JOIN LATERAL (
        SELECT coalesce(sum(line_value), 0) AS material_cost
        FROM marts.fct_po_lines p
        WHERE p.job_id = f.job_id AND p.received_date <= f.period_end
          AND NOT p.flag_received_before_order) mat
    CROSS JOIN LATERAL (
        SELECT coalesce(sum(amount) FILTER (WHERE invoice_date <= f.period_end), 0) AS billed,
               coalesce(sum(amount) FILTER (WHERE paid_date <= f.period_end), 0)    AS collected
        FROM marts.fct_invoices i WHERE i.job_id = f.job_id) inv
)
SELECT s.job_id,
       j.job_number,
       s.period_end,
       to_char(s.period_end, 'YYYYMMDD')::int                                      AS date_key,
       j.contract_value,
       -- actuals to date
       s.eng_hours + s.build_hours                                                 AS eng_build_hours_to_date,
       s.all_hours                                                                 AS labor_hours_to_date,
       round(s.labor_cost, 2)                                                      AS labor_cost_to_date,
       round(s.material_cost, 2)                                                   AS material_cost_to_date,
       -- PM's estimate to complete
       s.etc_eng_hours + s.etc_build_hours                                         AS etc_hours,
       s.etc_material_cost,
       -- estimate at completion
       round(coalesce(s.labor_cost / nullif(s.all_hours, 0), r.rate), 2)          AS blended_rate,
       round((s.etc_eng_hours + s.etc_build_hours)
             * coalesce(s.labor_cost / nullif(s.all_hours, 0), r.rate), 2)       AS etc_labor_cost,
       round(s.labor_cost + s.material_cost + s.etc_material_cost
             + (s.etc_eng_hours + s.etc_build_hours)
               * coalesce(s.labor_cost / nullif(s.all_hours, 0), r.rate), 2)     AS eac_cost,
       s.eng_hours + s.build_hours + s.etc_eng_hours + s.etc_build_hours          AS eac_eng_build_hours,
       j.est_eng_hours + j.est_build_hours                                         AS quoted_eng_build_hours,
       round(j.est_material_cost + j.est_labor_hours * r.rate, 2)                  AS quoted_cost,
       round(j.contract_value - (s.labor_cost + s.material_cost + s.etc_material_cost
             + (s.etc_eng_hours + s.etc_build_hours)
               * coalesce(s.labor_cost / nullif(s.all_hours, 0), r.rate)), 2)    AS projected_margin,
       round(1 - (s.labor_cost + s.material_cost + s.etc_material_cost
             + (s.etc_eng_hours + s.etc_build_hours)
               * coalesce(s.labor_cost / nullif(s.all_hours, 0), r.rate)) / j.contract_value, 4)
                                                                                    AS projected_margin_pct,
       round(1 - (j.est_material_cost + j.est_labor_hours * r.rate) / j.contract_value, 4)
                                                                                    AS quoted_margin_pct,
       round((s.eng_hours + s.build_hours)
             / nullif(s.eng_hours + s.build_hours + s.etc_eng_hours + s.etc_build_hours, 0), 4)
                                                                                    AS percent_complete,
       -- cash
       s.billed                                                                    AS billed_to_date,
       s.collected                                                                 AS collected_to_date,
       s.entered_by                                                                AS forecast_entered_by
FROM snap s
JOIN marts.dim_job j ON j.job_id = s.job_id
CROSS JOIN company_rate r;
CREATE UNIQUE INDEX IF NOT EXISTS fct_job_financials_monthly_pk ON marts.fct_job_financials_monthly (job_id, period_end);
