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

echo; echo "CI passed."
