-- =============================================================================
-- Step 6.1: who may ask for what, and a permanent record of every question.
--
--   access.roles        what a job function may see
--   access.role_models  which semantic models each role may query
--   access.users        each person and their role
--   access.audit_log    every request, allowed or refused (append-only)
--   keystone_reader     a database role that can only SELECT from semantic.*
-- =============================================================================

CREATE SCHEMA access;

CREATE TABLE access.roles (
    role         text PRIMARY KEY,
    description  text    NOT NULL,
    sees_people  boolean NOT NULL DEFAULT false     -- may break results down by employee
);

CREATE TABLE access.role_models (
    role   text NOT NULL REFERENCES access.roles,
    model  text NOT NULL,
    PRIMARY KEY (role, model)
);

CREATE TABLE access.users (
    user_id       text PRIMARY KEY,
    display_name  text    NOT NULL,
    role          text    NOT NULL REFERENCES access.roles,
    active        boolean NOT NULL DEFAULT true
);

CREATE TABLE access.audit_log (
    audit_id     bigserial PRIMARY KEY,
    asked_at     timestamptz NOT NULL DEFAULT now(),
    user_id      text NOT NULL,                     -- no foreign key: unknown users are logged too
    channel      text NOT NULL CHECK (channel IN ('cli', 'mcp', 'assistant', 'eval')),
    action       text NOT NULL CHECK (action IN ('query', 'search', 'describe', 'list')),
    request      jsonb NOT NULL,
    status       text NOT NULL CHECK (status IN ('ok', 'refused', 'error')),
    reason       text,
    sql_text     text,
    row_count    integer,
    duration_ms  integer
);
CREATE INDEX audit_log_recent ON access.audit_log (asked_at DESC);
CREATE INDEX audit_log_user   ON access.audit_log (user_id, asked_at DESC);

-- History can be added to, never rewritten: UPDATE, DELETE and TRUNCATE all fail.
CREATE FUNCTION access.audit_is_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'access.audit_log is append-only';
END $$;
CREATE TRIGGER audit_no_change BEFORE UPDATE OR DELETE ON access.audit_log
    FOR EACH ROW EXECUTE FUNCTION access.audit_is_append_only();
CREATE TRIGGER audit_no_truncate BEFORE TRUNCATE ON access.audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION access.audit_is_append_only();

-- Roles and people (the cast of Ridgeway Automation, plus you).
INSERT INTO access.roles (role, description, sees_people) VALUES
    ('analyst',         'Data team: every model, including people-level detail',   true),
    ('finance',         'Billing, cash, labor cost and job financials',            false),
    ('project_manager', 'Jobs, schedules, hours, parts and job financials',        true),
    ('purchasing',      'Purchase orders, vendors and the jobs they feed',         false),
    ('sales',           'Jobs and contract value',                                 false),
    ('engineering',     'Hours and jobs, without cost or people detail',           false);

INSERT INTO access.role_models (role, model) VALUES
    ('analyst', 'labor'), ('analyst', 'purchasing'), ('analyst', 'billing'),
    ('analyst', 'jobs'),  ('analyst', 'job_financials'),
    ('finance', 'billing'), ('finance', 'job_financials'), ('finance', 'labor'),
    ('project_manager', 'jobs'), ('project_manager', 'labor'),
    ('project_manager', 'purchasing'), ('project_manager', 'job_financials'),
    ('purchasing', 'purchasing'), ('purchasing', 'jobs'),
    ('sales', 'jobs'),
    ('engineering', 'labor'), ('engineering', 'jobs');

INSERT INTO access.users (user_id, display_name, role, active) VALUES
    ('umesh', 'Umesh (data analyst)',     'analyst',         true),
    ('mika',  'Mika (sales engineer)',    'sales',           true),
    ('ren',   'Ren (project manager)',    'project_manager', true),
    ('yui',   'Yui (buyer)',              'purchasing',      true),
    ('hana',  'Hana (finance)',           'finance',         true),
    ('taro',  'Taro (engineering)',       'engineering',     true),
    ('kenji', 'Kenji (left the company)', 'project_manager', false);

-- The database's own guard: a role that can read the semantic layer and nothing
-- else. Every certified query runs as this role inside a READ ONLY transaction,
-- so even a bug in the compiler could not touch raw, staging, marts or access.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'keystone_reader') THEN
        CREATE ROLE keystone_reader NOLOGIN;
    END IF;
END $$;
GRANT USAGE ON SCHEMA semantic TO keystone_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA semantic TO keystone_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA semantic GRANT SELECT ON TABLES TO keystone_reader;
