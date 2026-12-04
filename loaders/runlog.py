"""
The pipeline's logbook: start, finish and fail runs; read and move watermarks.

A run row is committed as 'running' BEFORE any work starts. If the process
crashes halfway, that row stays 'running' and the health check in Step 2.4
reports it, instead of the failure going unnoticed.
"""
from __future__ import annotations

from datetime import datetime

import psycopg


def start(wh: psycopg.Connection, pipeline: str, source_object: str,
          watermark_from: datetime | None = None) -> int:
    run_id = wh.execute(
        "INSERT INTO ops.load_runs (pipeline, source_object, watermark_from) "
        "VALUES (%s, %s, %s) RETURNING run_id", (pipeline, source_object, watermark_from)).fetchone()[0]
    wh.commit()
    return run_id


def succeed(wh: psycopg.Connection, run_id: int, rows: int,
            watermark_to: datetime | None = None, commit: bool = True) -> None:
    wh.execute("UPDATE ops.load_runs SET status = 'succeeded', finished_at = now(), "
               "rows_loaded = %s, watermark_to = %s WHERE run_id = %s", (rows, watermark_to, run_id))
    if commit:
        wh.commit()


def fail(wh: psycopg.Connection, run_id: int, exc: BaseException) -> None:
    wh.execute("UPDATE ops.load_runs SET status = 'failed', finished_at = now(), error = %s "
               "WHERE run_id = %s", (f"{type(exc).__name__}: {exc}"[:2000], run_id))
    wh.commit()


def get_watermark(wh: psycopg.Connection, pipeline: str, source_object: str) -> datetime | None:
    row = wh.execute("SELECT high_watermark FROM ops.watermarks WHERE pipeline = %s AND source_object = %s",
                     (pipeline, source_object)).fetchone()
    return row[0] if row else None


def set_watermark(wh: psycopg.Connection, pipeline: str, source_object: str, value: datetime) -> None:
    wh.execute("INSERT INTO ops.watermarks (pipeline, source_object, high_watermark) VALUES (%s, %s, %s) "
               "ON CONFLICT (pipeline, source_object) DO UPDATE "
               "SET high_watermark = EXCLUDED.high_watermark, updated_at = now()",
               (pipeline, source_object, value))


def recent(wh: psycopg.Connection, limit: int = 20) -> list[tuple]:
    return wh.execute(
        "SELECT run_id, pipeline, source_object, status, rows_loaded, "
        "       to_char(started_at, 'YYYY-MM-DD HH24:MI:SS'), "
        "       round(extract(epoch FROM finished_at - started_at)::numeric, 2), "
        "       left(coalesce(error, ''), 60) "
        "FROM ops.load_runs ORDER BY run_id DESC LIMIT %s", (limit,)).fetchall()