"""
Command line for the warehouse loaders.

    python -m loaders migrate      # create or upgrade warehouse tables
    python -m loaders erp          # copy changed ERP rows into the raw layer
    python -m loaders timekeeping  # load new daily timekeeping files
    python -m loaders runs         # show the most recent load runs
    python -m loaders health       # check that everything is running, complete and current
    python -m loaders build        # refresh the marts (dimensions and facts)
    python -m loaders cycle        # erp + timekeeping + build + health: what the scheduler runs
    python -m loaders dq           # data-quality tests; add --verify to check against the answer key
"""
from __future__ import annotations

import argparse

from . import db, runlog
from .migrate import migrate


def main() -> None:
    ap = argparse.ArgumentParser(prog="loaders", description="Keystone warehouse loaders")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate", help="apply new warehouse migrations")
    sub.add_parser("erp", help="incremental copy of the ERP into raw")
    sub.add_parser("timekeeping", help="load new timekeeping files into raw")
    sub.add_parser("health", help="run health checks; exit code 1 if anything fails")
    sub.add_parser("build", help="refresh the marts in one transaction")
    sub.add_parser("cycle", help="erp + timekeeping + build + health in one go")
    dq = sub.add_parser("dq", help="data-quality tests; exit code 1 if any test fails")
    dq.add_argument("--verify", action="store_true", help="also measure detectors against the answer key")
    runs = sub.add_parser("runs", help="show recent load runs")
    runs.add_argument("--limit", type=int, default=15)
    args = ap.parse_args()

    if args.cmd == "migrate":
        with db.warehouse() as conn:
            done = migrate(conn)
        print("Applied: " + ", ".join(done) if done else "Warehouse is up to date.")

    elif args.cmd == "erp":
        from .erp import load_all, print_results
        print_results(load_all())

    elif args.cmd == "timekeeping":
        from .timekeeping import load_all, print_summary
        summary = load_all()
        print_summary(summary)
        if summary["failed"]:
            raise SystemExit(1)

    elif args.cmd == "health":
        from .health import alert, print_results, run_checks
        results = run_checks()
        print_results(results)
        print(f"  Alerting: {alert(results)}\n")
        if any(r.status == "fail" for r in results):
            raise SystemExit(1)

    elif args.cmd == "build":
        from .build import build_all, print_results
        print_results(build_all())

    elif args.cmd == "cycle":
        from .cycle import run_cycle
        from .erp import print_results as print_erp
        from .health import print_results as print_health
        from .timekeeping import print_summary
        out = run_cycle()
        if out["erp_error"]:
            print(f"\n  ERP: {out['erp_error']}")
        else:
            print_erp(out["erp"])
        print_summary(out["files"])
        if out["build_error"]:
            print(f"  Build: {out['build_error']}")
        else:
            from .build import print_results as print_build
            print_build(out["build"])
        print_health(out["health"])
        print(f"  Alerting: {out['alert']}\n")
        if not out["ok"]:
            raise SystemExit(1)

    elif args.cmd == "dq":
        from . import dq as dqmod
        with db.warehouse() as conn:
            results = dqmod.run(conn)
            dqmod.print_results(results)
            failed = any(r["status"] == "fail" for r in results)
            if args.verify:
                rows = dqmod.verify(conn)
                dqmod.print_verify(rows)
                failed = failed or any(r["missed"] or r["false_alarms"] for r in rows)
        if failed:
            raise SystemExit(1)

    elif args.cmd == "runs":
        with db.warehouse() as conn:
            rows = runlog.recent(conn, args.limit)
        print(f"\n  {'run':>5}  {'pipeline':<12}{'source':<36}{'status':<11}{'rows':>8}  {'started':<20}{'secs':>6}  error")
        for r in rows:
            rows_txt = f"{r[4]:,}" if r[4] is not None else "-"
            print(f"  {r[0]:>5}  {r[1]:<12}{r[2]:<36}{r[3]:<11}{rows_txt:>8}  {r[5]:<20}{(r[6] or 0):>6}  {r[7]}")
        print()


if __name__ == "__main__":
    main()
