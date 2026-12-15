"""
Step 6.1: who may ask for what, and a permanent record of every question.

Every question reaches the data through three guards, from the outside in:

  1. Policy (this file): each person has a role; a role may query only some
     semantic models, and only roles that "see people" may group or filter
     by employee.
  2. Compiler (query.py): every name must come from the catalog, every value
     is a parameter, results are capped.
  3. Database: the query runs READ ONLY as keystone_reader, a role that can
     SELECT from the semantic schema and nothing else.

Every request, allowed or refused, is written to access.audit_log, which the
database refuses to update, delete or truncate.

The CLI, the MCP server (6.2) and the Claude assistant (6.3) all call ask() and
find() here, so the rules are written once and enforced everywhere.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import date

import psycopg

from . import query as q
from . import search as s
from .catalog import Catalog

PEOPLE_DIMENSIONS = frozenset({"employee_name"})
CHANNELS = ("cli", "mcp", "assistant", "eval", "web", "agent")
# Service accounts belong to one program and may only be used through its channel,
# so nobody can borrow the agent's identity from the CLI, MCP or the web app.
SERVICE_ACCOUNTS = {"jobwatch": "agent"}


class AccessDenied(Exception):
    """The person exists, but this request is outside what their role may see."""


@dataclass(frozen=True)
class Principal:
    user_id: str
    display_name: str
    role: str
    models: frozenset[str]
    sees_people: bool


# ----------------------------------------------------------------------------- policy

def load_principal(conn: psycopg.Connection, user_id: str) -> Principal:
    with conn.transaction():
        row = conn.execute("""
            SELECT u.display_name, u.role, u.active, r.sees_people,
                   COALESCE(array_agg(rm.model ORDER BY rm.model) FILTER (WHERE rm.model IS NOT NULL), '{}')
            FROM access.users u
            JOIN access.roles r USING (role)
            LEFT JOIN access.role_models rm USING (role)
            WHERE u.user_id = %s
            GROUP BY u.display_name, u.role, u.active, r.sees_people""", [user_id]).fetchone()
    if row is None:
        raise AccessDenied(f"unknown user '{user_id}'")
    if not row[2]:
        raise AccessDenied(f"user '{user_id}' is no longer active")
    return Principal(user_id, row[0], row[1], frozenset(row[4]), row[3])


def check_query(p: Principal, cat: Catalog, measures: list[str],
                by: list[str] | None = None, where: dict | None = None) -> None:
    """Raise AccessDenied (or KeyError for an unknown measure) if p may not ask this."""
    for name in measures:
        model = cat.measure(name).model
        if model not in p.models:
            raise AccessDenied(
                f"{p.user_id} ({p.role}) may not query '{name}', which lives in model '{model}'. "
                f"Allowed models: {', '.join(sorted(p.models)) or 'none'}")
    people = PEOPLE_DIMENSIONS & {*(by or []), *(where or {})}
    if people and not p.sees_people:
        raise AccessDenied(f"role '{p.role}' may not break results down by person "
                           f"({', '.join(sorted(people))})")


def allowed_measures(p: Principal, cat: Catalog) -> list[str]:
    return [m.name for m in cat.measures.values() if m.model in p.models]


def visible(p: Principal, cat: Catalog, hit: dict) -> bool:
    """May p see this search result? Measures by model; job documents need the jobs model."""
    if hit["kind"] == "measure":
        return hit["ref"] in cat.measures and cat.measures[hit["ref"]].model in p.models
    return "jobs" in p.models


# ----------------------------------------------------------------------------- audit

def audit(conn: psycopg.Connection, user_id: str, channel: str, action: str, request: dict,
          status: str, reason: str | None = None, sql: str | None = None,
          row_count: int | None = None, duration_ms: int | None = None) -> None:
    with conn.transaction():
        conn.execute("""
            INSERT INTO access.audit_log
                (user_id, channel, action, request, status, reason, sql_text, row_count, duration_ms)
            VALUES (%s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s)""",
            [user_id, channel, action, json.dumps(request, default=str), status, reason, sql,
             row_count, duration_ms])


def _message(exc: BaseException) -> str:
    return str(exc.args[0]) if exc.args else str(exc)


def _guarded(conn, user_id, channel, action, request, work):
    """Run work(principal); audit the outcome whatever happens; re-raise refusals and errors."""
    if channel not in CHANNELS:
        raise ValueError(f"unknown channel '{channel}'")
    conn.autocommit = True               # each step below is its own transaction
    started = time.monotonic()
    ms = lambda: int((time.monotonic() - started) * 1000)
    try:
        if SERVICE_ACCOUNTS.get(user_id, channel) != channel:
            raise AccessDenied(f"'{user_id}' is a service account; it can only be used through '{SERVICE_ACCOUNTS[user_id]}'")
        p = load_principal(conn, user_id)
        result, sql, rows = work(p)
    except (AccessDenied, KeyError, ValueError) as exc:
        audit(conn, user_id, channel, action, request, "refused", _message(exc), duration_ms=ms())
        raise
    except Exception as exc:
        audit(conn, user_id, channel, action, request, "error", f"{type(exc).__name__}: {_message(exc)}",
              duration_ms=ms())
        raise
    audit(conn, user_id, channel, action, request, "ok", sql=sql, row_count=rows, duration_ms=ms())
    return result


# ----------------------------------------------------------------------------- the two doors

def ask(conn: psycopg.Connection, cat: Catalog, user_id: str, measures: list[str],
        by: list[str] | None = None, where: dict | None = None, date_from: date | None = None,
        date_to: date | None = None, limit: int = q.MAX_ROWS, channel: str = "cli") -> q.Result:
    """Answer a certified-measure question for user_id, or refuse; audited either way."""
    request = {"measures": measures, "by": by or [], "where": where or {},
               "from": date_from, "to": date_to, "limit": limit}

    def work(p: Principal):
        check_query(p, cat, measures, by, where)
        r = q.run(conn, cat, measures, by=by, where=where, date_from=date_from, date_to=date_to, limit=limit)
        return r, r.sql, len(r.rows)

    return _guarded(conn, user_id, channel, "query", request, work)


def find(conn: psycopg.Connection, cat: Catalog, user_id: str, question: str, k: int = 5,
         kind: str | None = None, channel: str = "cli") -> list[dict]:
    """Semantic search, showing only what user_id may see; audited either way."""
    request = {"question": question, "k": k, "kind": kind}

    def work(p: Principal):
        hits = [h for h in s.search(conn, question, k=k * 4, kind=kind) if visible(p, cat, h)][:k]
        return hits, None, len(hits)

    return _guarded(conn, user_id, channel, "search", request, work)


def measure_card(m) -> dict:
    return {"name": m.name, "label": m.label, "model": m.model, "unit": m.unit, "owner": m.owner,
            "description": m.description}


def catalog_for(conn: psycopg.Connection, cat: Catalog, user_id: str, channel: str = "cli") -> dict:
    """The part of the catalog user_id may use: measures, plus each model's dimensions."""
    def work(p: Principal):
        models = {name: {"description": md.description,
                         "dimensions": [d for d in md.dimensions
                                        if p.sees_people or d not in PEOPLE_DIMENSIONS],
                         "time_column": md.time_column}
                  for name, md in cat.models.items() if name in p.models}
        measures = [measure_card(m) for m in cat.measures.values() if m.model in p.models]
        view = {"user": p.user_id, "role": p.role, "models": models, "measures": measures}
        return view, None, len(measures)

    return _guarded(conn, user_id, channel, "list", {}, work)


def describe(conn: psycopg.Connection, cat: Catalog, user_id: str, name: str, channel: str = "cli") -> dict:
    """One measure's full certified definition: formula, DAX, SQL and owner."""
    def work(p: Principal):
        check_query(p, cat, [name])
        m = cat.measure(name)
        card = {**measure_card(m), "sql": m.sql, "dax": m.dax, "certified": m.certified,
                "version": m.version,
                "dimensions": [d for d in cat.models[m.model].dimensions
                               if p.sees_people or d not in PEOPLE_DIMENSIONS],
                "time_column": cat.models[m.model].time_column}
        return card, None, 1

    return _guarded(conn, user_id, channel, "describe", {"measure": name}, work)


def recent(conn: psycopg.Connection, limit: int = 20, user_id: str | None = None) -> list[tuple]:
    with conn.transaction():
        return conn.execute("""
            SELECT audit_id, to_char(asked_at, 'YYYY-MM-DD HH24:MI:SS'), user_id, channel, action, status,
                   COALESCE(reason, ''), row_count, duration_ms, request
            FROM access.audit_log
            WHERE %s::text IS NULL OR user_id = %s
            ORDER BY audit_id DESC LIMIT %s""", [user_id, user_id, limit]).fetchall()


def users(conn: psycopg.Connection) -> list[tuple]:
    with conn.transaction():
        return conn.execute("""
            SELECT u.user_id, u.display_name, u.role, u.active, r.sees_people,
                   string_agg(rm.model, ', ' ORDER BY rm.model)
            FROM access.users u JOIN access.roles r USING (role)
            LEFT JOIN access.role_models rm USING (role)
            GROUP BY u.user_id, u.display_name, u.role, u.active, r.sees_people
            ORDER BY u.active DESC, u.user_id""").fetchall()
