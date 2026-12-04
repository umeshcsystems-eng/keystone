"""
Command line for the warehouse loaders.

    python -m loaders migrate      # create or upgrade warehouse tables
"""
from __future__ import annotations

import argparse

from . import db
from .migrate import migrate


def main() -> None:
    ap = argparse.ArgumentParser(prog="loaders", description="Keystone warehouse loaders")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate", help="apply new warehouse migrations")
    args = ap.parse_args()

    if args.cmd == "migrate":
        with db.warehouse() as conn:
            done = migrate(conn)
        print("Applied: " + ", ".join(done) if done else "Warehouse is up to date.")


if __name__ == "__main__":
    main()