-- =============================================================================
-- 010 Data quality: results of every data-quality run, and the latest batch.
--   tests    (severity 'error') must pass; any failure fails the run and CI
--   monitors (severity 'warn')  count known source problems the pipeline
--                               handles (quarantined, flagged); they are
--                               reported, not failed
-- =============================================================================
CREATE TABLE IF NOT EXISTS ops.dq_results (
    result_id     bigserial   PRIMARY KEY,
    checked_at    timestamptz NOT NULL DEFAULT now(),
    check_name    text        NOT NULL,
    category      text        NOT NULL,     -- unique, not_null, relationship, accepted_values, reconciliation, range, monitor
    severity      text        NOT NULL CHECK (severity IN ('error', 'warn')),
    status        text        NOT NULL CHECK (status IN ('pass', 'warn', 'fail')),
    failing_rows  integer     NOT NULL,
    sample        text                      -- up to 5 failing keys, for debugging
);
CREATE INDEX IF NOT EXISTS dq_results_recent_idx ON ops.dq_results (checked_at DESC);

CREATE OR REPLACE VIEW ops.v_latest_dq AS
SELECT check_name, category, severity, status, failing_rows, sample, checked_at
FROM ops.dq_results
WHERE checked_at = (SELECT max(checked_at) FROM ops.dq_results);
