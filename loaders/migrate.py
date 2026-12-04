"""
Applies warehouse/migrations/*.sql in order, each exactly once.

Every applied file is recorded in ops.schema_migrations with a checksum. If
someone edits a file that was already applied, the runner refuses to continue:
the database and the code would disagree. The fix is a new migration, never an
edit to an old one. This is how teams change a shared database safely.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import psycopg

MIGRATIONS = Path(__file__).resolve().parents[1] / "warehouse" / "migrations"


def migrate(conn: psycopg.Connection) -> list[str]:
    conn.execute("CREATE SCHEMA IF NOT EXISTS ops")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ops.schema_migrations (
            version     text PRIMARY KEY,
            checksum    text NOT NULL,
            applied_at  timestamptz NOT NULL DEFAULT now()
        )""")
    conn.commit()
    applied = dict(conn.execute("SELECT version, checksum FROM ops.schema_migrations").fetchall())

    newly_applied = []
    for path in sorted(MIGRATIONS.glob("*.sql")):
        sql = path.read_text(encoding="utf-8")
        checksum = hashlib.sha256(sql.encode()).hexdigest()[:16]
        if path.name in applied:
            if applied[path.name] != checksum:
                raise SystemExit(f"{path.name} was changed after it was applied. "
                                 "Write a new migration instead of editing an old one.")
            continue
        with conn.transaction():          # all of the file, or none of it
            conn.execute(sql)
            conn.execute("INSERT INTO ops.schema_migrations (version, checksum) VALUES (%s, %s)",
                         (path.name, checksum))
        newly_applied.append(path.name)
    return newly_applied