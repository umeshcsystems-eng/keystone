-- =============================================================================
-- 001 Foundation: the layers of the warehouse and the pipeline's own logbook.
--   raw  - exact copies of source data, all text, never edited
--   ops  - operational metadata: every load run and where each source left off
-- =============================================================================
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS ops;

-- One row per load attempt. Answers "what ran, when, how much, did it work?"
CREATE TABLE IF NOT EXISTS ops.load_runs (
    run_id          bigserial PRIMARY KEY,
    pipeline        text        NOT NULL,              -- 'erp' or 'timekeeping'
    source_object   text        NOT NULL,              -- ERP table name or file name
    status          text        NOT NULL DEFAULT 'running'
                                CHECK (status IN ('running', 'succeeded', 'failed')),
    started_at      timestamptz NOT NULL DEFAULT now(),
    finished_at     timestamptz,
    rows_loaded     integer,
    watermark_from  timestamp,                         -- incremental window start (exclusive)
    watermark_to    timestamp,                         -- incremental window end (inclusive)
    error           text
);
CREATE INDEX IF NOT EXISTS load_runs_recent_idx ON ops.load_runs (pipeline, source_object, started_at DESC);

-- Where each incremental source left off: "I have copied everything up to here."
CREATE TABLE IF NOT EXISTS ops.watermarks (
    pipeline        text        NOT NULL,
    source_object   text        NOT NULL,
    high_watermark  timestamp   NOT NULL,
    updated_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (pipeline, source_object)
);
