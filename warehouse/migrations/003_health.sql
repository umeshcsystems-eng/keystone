-- =============================================================================
-- 003 Health: a history of every health check result, and a view of the
-- latest batch of results, which dashboards and the assistant can read.
-- =============================================================================
CREATE TABLE IF NOT EXISTS ops.health_results (
    result_id   bigserial   PRIMARY KEY,
    checked_at  timestamptz NOT NULL DEFAULT now(),
    check_name  text        NOT NULL,
    subject     text        NOT NULL,                 -- e.g. a table name or 'pipeline'
    status      text        NOT NULL CHECK (status IN ('ok', 'warn', 'fail')),
    detail      text        NOT NULL
);
CREATE INDEX IF NOT EXISTS health_results_recent_idx ON ops.health_results (check_name, subject, checked_at DESC);

-- The most recent batch of checks. Every result in one batch shares the same
-- checked_at (now() is fixed for the whole transaction), so the latest batch is
-- simply the rows with the newest checked_at. Problems that were fixed since
-- the previous batch disappear from this view instead of lingering.
CREATE OR REPLACE VIEW ops.v_latest_health AS
SELECT check_name, subject, status, detail, checked_at
FROM ops.health_results
WHERE checked_at = (SELECT max(checked_at) FROM ops.health_results);