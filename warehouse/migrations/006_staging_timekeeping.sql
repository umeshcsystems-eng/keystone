-- =============================================================================
-- 006 Staging (timekeeping): one typed row per time entry, with quality flags.
--
-- raw.timekeeping_entries keeps every line of every file, so the same entry can
-- appear several times:
--   * an exact duplicate inside one file (sent twice)
--   * a late correction: same entry_id re-sent days later with new hours
-- Rule: the version submitted LAST wins (ties broken by file, then line).
--
-- Then every surviving entry is checked. Problems are FLAGGED, never deleted:
-- facts use only valid rows, and invalid ones stay visible in the quarantine
-- view, where someone can fix them at the source. Silently dropping hours
-- would make labor cost wrong with no trace of why.
-- =============================================================================

-- Performance note: each CTE is MATERIALIZED, i.e. computed once. Without
-- this, a filter such as WHERE is_valid lets the planner push the condition
-- down and re-scan the job and employee lookups for every one of ~125,000
-- entries (minutes instead of a second).
CREATE OR REPLACE VIEW staging.stg_time_entries AS
WITH typed AS MATERIALIZED (
    SELECT entry_id::bigint                         AS entry_id,
           trim(employee_id)                        AS employee_id,
           work_date::date                          AS work_date,
           nullif(upper(trim(job_number)), '')      AS job_number,     -- ' j-24017 ' -> 'J-24017'
           job_number                               AS job_number_as_received,
           upper(trim(labor_code))                  AS labor_code,
           hours::numeric(6,2)                      AS hours,
           submitted_at::timestamp                  AS submitted_at,
           _file_name, _line_number
    FROM raw.timekeeping_entries
),
versions AS MATERIALIZED (
    SELECT entry_id,
           count(*)                                 AS versions_received,
           count(DISTINCT hours)                    AS distinct_hours_values
    FROM typed GROUP BY entry_id
),
latest AS MATERIALIZED (
    SELECT DISTINCT ON (entry_id) *
    FROM typed
    ORDER BY entry_id, submitted_at DESC, _file_name DESC, _line_number DESC
),
jobs AS MATERIALIZED (SELECT job_number, job_id FROM staging.stg_jobs),
emps AS MATERIALIZED (SELECT employee_id, termination_date FROM staging.stg_employees)
SELECT l.entry_id, l.employee_id, l.work_date, l.job_number, j.job_id, l.labor_code, l.hours,
       l.submitted_at, l._file_name AS source_file, l._line_number AS source_line,
       v.versions_received,
       v.distinct_hours_values > 1                                   AS was_corrected,
       coalesce(l.job_number_as_received, '') <> coalesce(l.job_number, '')
                                                                     AS job_number_reformatted,
       -- blocking problems: the entry cannot be costed correctly
       (l.job_number IS NOT NULL AND j.job_id IS NULL)               AS flag_unknown_job,
       (l.hours <= 0 OR l.hours > 16)                                AS flag_hours_out_of_range,
       (e.employee_id IS NULL)                                       AS flag_unknown_employee,
       (e.termination_date IS NOT NULL AND l.work_date >= e.termination_date)
                                                                     AS flag_after_termination,
       NOT ( (l.job_number IS NOT NULL AND j.job_id IS NULL)
          OR (l.hours <= 0 OR l.hours > 16)
          OR (e.employee_id IS NULL)
          OR (e.termination_date IS NOT NULL AND l.work_date >= e.termination_date) )
                                                                     AS is_valid
FROM latest l
JOIN versions v USING (entry_id)
LEFT JOIN jobs j ON j.job_number = l.job_number
LEFT JOIN emps e ON e.employee_id = l.employee_id;

-- Entries that facts will exclude, with readable reasons. This is the work
-- list for whoever owns timekeeping data quality.
CREATE OR REPLACE VIEW staging.quarantine_time_entries AS
SELECT entry_id, employee_id, work_date, job_number, labor_code, hours, source_file, source_line,
       array_to_string(array_remove(ARRAY[
           CASE WHEN flag_unknown_job        THEN 'job number not found' END,
           CASE WHEN flag_hours_out_of_range THEN 'hours outside 0-16' END,
           CASE WHEN flag_unknown_employee   THEN 'employee not found' END,
           CASE WHEN flag_after_termination  THEN 'worked after termination date' END
       ], NULL), '; ')                                               AS reasons
FROM staging.stg_time_entries
WHERE NOT is_valid;
