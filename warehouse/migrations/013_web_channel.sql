-- =============================================================================
-- Step 7.1: the web chat is a fifth door into the same tools, audited as 'web'.
-- =============================================================================

ALTER TABLE access.audit_log DROP CONSTRAINT audit_log_channel_check;
ALTER TABLE access.audit_log ADD CONSTRAINT audit_log_channel_check
    CHECK (channel IN ('cli', 'mcp', 'assistant', 'eval', 'web'));
