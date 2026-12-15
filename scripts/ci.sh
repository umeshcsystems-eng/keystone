#!/usr/bin/env bash
# =============================================================================
# The whole project, from nothing, exactly as CI runs it.
# Fails on the first error (set -e), so a red CI run points at the broken step.
# Needs: Postgres reachable via ERP_DSN and WAREHOUSE_DSN, both databases empty.
# =============================================================================
set -euo pipefail

step() { echo; echo "=== $1"; }

step "1. Unit tests (generator determinism, no future leakage, realism)"
pytest -q

step "2. Source systems: ERP + timekeeping files up to 30 Nov 2026"
python -m generator init
python -m generator run --as-of 2026-11-30

step "3. Warehouse from migrations only, then a full pipeline cycle"
python -m loaders migrate
python -m loaders cycle

step "4. Three more simulated days, a cycle after each"
python simulate.py --days 3

step "5. Idempotency: a cycle with no new source data loads nothing"
python -m loaders cycle | tee /tmp/second_cycle.txt
grep -q "Loaded now:              0" /tmp/second_cycle.txt

step "6. Data quality: tests must pass; detectors must catch every planted problem"
python -m loaders dq --verify

step "7. Semantic layer: catalog, parity of every measure, safe query, search"
python -m semantic sync
python -m semantic parity
python -m semantic query on_time_delivery_pct --by vendor_name --where item_category=Robot
python -m semantic search "which suppliers deliver late" -k 3
python -m semantic recall
if python -m semantic query po_spend --by "vendor_name; DROP TABLE marts.dim_job" 2>/dev/null; then
    echo "SAFETY FAILURE: an invalid dimension was accepted"; exit 1
fi

step "8. Access: roles are enforced, every request is audited, history can't be rewritten"
python -m semantic users
python -m semantic query labor_cost --by team --as hana
if python -m semantic query labor_cost --as mika 2>/dev/null; then
    echo "ACCESS FAILURE: sales was allowed to see labor cost"; exit 1
fi
if python -m semantic query labor_cost --by employee_name --as hana 2>/dev/null; then
    echo "ACCESS FAILURE: finance was allowed people-level detail"; exit 1
fi
if python -m semantic query job_count --as kenji 2>/dev/null; then
    echo "ACCESS FAILURE: an inactive user was allowed in"; exit 1
fi
python -m semantic audit --limit 10 | tee /tmp/audit.txt
grep -q "refused" /tmp/audit.txt
python - <<'PY'
import psycopg, os
with psycopg.connect(os.environ["WAREHOUSE_DSN"]) as conn:
    try:
        conn.execute("DELETE FROM access.audit_log")
    except psycopg.errors.RaiseException:
        print("audit log refused a DELETE: append-only holds")
    else:
        raise SystemExit("AUDIT FAILURE: rows were deleted from the audit log")
    conn.rollback()
    conn.execute("SET ROLE keystone_reader")
    try:
        conn.execute("SELECT 1 FROM marts.fct_labor_hours LIMIT 1")
    except psycopg.errors.InsufficientPrivilege:
        print("keystone_reader cannot read marts: database guard holds")
    else:
        raise SystemExit("ACCESS FAILURE: keystone_reader can read marts")
PY

step "9. MCP server: four read-only tools, started the way Claude Desktop starts it"
python scripts/mcp_smoke.py

step "10. Web app: chat (streamed answers, refusals) and dashboards (role-locked tiles), audited as 'web'"
python scripts/web_smoke.py

step "11. Job Watch tools (Step 8.2): read-only, role-checked, audited as 'agent'"
python -m jobwatch tool list_open_jobs > /tmp/open_jobs.json
JOB=$(python -c "import json; print(json.load(open('/tmp/open_jobs.json'))['jobs'][0]['job_number'])")
for t in get_schedule get_parts get_hours get_forecast; do python -m jobwatch tool $t "$JOB" > /dev/null; done
if python -m jobwatch tool get_parts NO-SUCH-JOB 2>/dev/null; then
    echo "TOOL FAILURE: an unknown job was accepted"; exit 1
fi
if python -m jobwatch tool get_parts "$JOB" --as mika 2>/dev/null; then
    echo "ACCESS FAILURE: a sales user could run the agent's tools"; exit 1
fi
if python -m semantic query labor_cost --as jobwatch 2>/dev/null; then
    echo "ACCESS FAILURE: the agent's service account was usable from the CLI"; exit 1
fi
python - <<'PY'
import psycopg, os
with psycopg.connect(os.environ["WAREHOUSE_DSN"]) as conn:
    rows = dict(conn.execute("""SELECT status, count(*) FROM access.audit_log
                                WHERE channel = 'agent' GROUP BY status""").fetchall())
    n = conn.execute("""SELECT count(*) FROM access.audit_log WHERE user_id = 'jobwatch' AND channel <> 'agent'
                        AND status = 'ok'""").fetchone()[0]
print(f"agent calls in the audit log: {rows}")
assert rows.get("ok", 0) >= 5 and rows.get("refused", 0) >= 2, "AUDIT FAILURE: agent calls not logged"
assert n == 0, "ACCESS FAILURE: the service account succeeded outside its channel"
PY

step "12. Job Watch agent loop (Step 8.3), with the scripted model: no API key, no cost"
python -m jobwatch run --model facts > /tmp/jobwatch_run.txt
RUN=$(python -c "import glob, os; print(max(glob.glob('jobwatch/results/facts-*.json'), key=os.path.getmtime))")
python - "$RUN" <<'PY'
import json, sys
out = json.load(open(sys.argv[1]))
jobs = out["jobs"].values()
assert jobs and all(j["decided"] and not j["problems"] and not j["error"] for j in jobs), "AGENT FAILURE: a job wasn't cleanly decided"
print(f"{len(out['jobs'])} jobs reviewed, {sum(j['at_risk'] for j in jobs)} flagged, every verdict passed validation")
PY
# write to a file, then show the top: piping into head can kill python mid-print (a flaky "broken pipe")
python -m jobwatch grade --from "$RUN" > /tmp/jobwatch_grade.txt
head -4 /tmp/jobwatch_grade.txt

echo; echo "CI passed."
