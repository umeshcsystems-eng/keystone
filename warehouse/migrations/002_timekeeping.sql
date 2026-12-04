-- =============================================================================
-- 002 Timekeeping: raw landing table for the daily CSV files, plus a manifest
-- of every file loaded. Files are loaded once; the manifest's checksum proves
-- a file was not changed after it was loaded.
-- =============================================================================

-- Every row of every file, exactly as received (all text), with its lineage:
-- which file and which line it came from. Duplicates and corrections are KEPT
-- here on purpose; staging decides which version wins.
CREATE TABLE IF NOT EXISTS raw.timekeeping_entries (
    entry_id        text,
    employee_id     text,
    work_date       text,
    job_number      text,
    labor_code      text,
    hours           text,
    submitted_at    text,
    _file_name      text        NOT NULL,
    _line_number    integer     NOT NULL,
    _run_id         bigint      NOT NULL,
    _loaded_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (_file_name, _line_number)
);

-- The manifest: one row per file successfully loaded.
CREATE TABLE IF NOT EXISTS ops.loaded_files (
    file_name       text        PRIMARY KEY,          -- path relative to the landing folder
    file_date       date        NOT NULL,
    sha256          text        NOT NULL,
    rows_loaded     integer     NOT NULL,
    run_id          bigint      NOT NULL,
    loaded_at       timestamptz NOT NULL DEFAULT now()
);