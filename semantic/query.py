"""
The safe query compiler: turns (measures, dimensions, filters) into SQL using
ONLY names from the catalog.

Why this matters: an assistant (or a person) never writes SQL. It asks for
"on_time_delivery_pct by vendor_name where item_category = Robot". Every
identifier is checked against the catalog; every value is passed as a query
parameter, never pasted into the SQL text. The query runs in a READ ONLY
transaction with a statement timeout and a row limit. Nothing it can be asked
for can change data or reach a table outside the semantic layer.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import psycopg

from .catalog import Catalog

MAX_ROWS = 1000
TIMEOUT = "5s"


@dataclass
class Result:
    columns: list[str]
    rows: list[tuple]
    sql: str
    params: list
    model: str
    measures: list[dict]


def compile_query(cat: Catalog, measures: list[str], by: list[str] | None = None,
                  where: dict | None = None, date_from: date | None = None, date_to: date | None = None,
                  limit: int = MAX_ROWS, sql_overrides: dict[str, str] | None = None) -> tuple[str, list, str]:
    by, where, overrides = by or [], where or {}, sql_overrides or {}
    if not measures:
        raise ValueError("ask for at least one measure")
    ms = [cat.measure(m) for m in measures]
    models = {m.model for m in ms}
    if len(models) != 1:
        raise ValueError(f"measures come from different models ({', '.join(sorted(models))}); ask separately")
    model = cat.models[models.pop()]
    for d in [*by, *where]:
        if d not in model.dimensions:
            raise ValueError(f"'{d}' is not a dimension of model '{model.name}'. "
                             f"Allowed: {', '.join(model.dimensions)}")
    if (date_from or date_to) and not model.time_column:
        raise ValueError(f"model '{model.name}' has no date to filter on")

    select = [*by, *(f"{overrides.get(m.name, m.sql)} AS {m.name}" for m in ms)]
    conditions, params = [], []
    for col, val in where.items():
        if isinstance(val, (list, tuple, set)):
            conditions.append(f"{col} = ANY(%s)")
            params.append(list(val))
        elif val is None:
            conditions.append(f"{col} IS NULL")
        else:
            conditions.append(f"{col} = %s")
            params.append(val)
    if date_from:
        conditions.append(f"{model.time_column} >= %s")
        params.append(date_from)
    if date_to:
        conditions.append(f"{model.time_column} <= %s")
        params.append(date_to)

    sql = f"SELECT {', '.join(select)}\nFROM semantic.{model.name}"
    if conditions:
        sql += "\nWHERE " + " AND ".join(conditions)
    if by:
        sql += f"\nGROUP BY {', '.join(by)}\nORDER BY {', '.join(by)}"
    sql += f"\nLIMIT {min(int(limit), MAX_ROWS)}"
    return sql, params, model.name


def run(conn: psycopg.Connection, cat: Catalog, measures: list[str], **kwargs) -> Result:
    sql, params, model = compile_query(cat, measures, **kwargs)
    with conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        conn.execute("SET LOCAL ROLE keystone_reader")       # can SELECT semantic.* and nothing else
        conn.execute(f"SET LOCAL statement_timeout = '{TIMEOUT}'")
        cur = conn.execute(sql, params)
        rows = cur.fetchall()
        cols = [d.name for d in cur.description]
    defs = [{"name": m.name, "label": m.label, "unit": m.unit, "description": m.description,
             "owner": m.owner, "sql": m.sql} for m in (cat.measure(n) for n in measures)]
    return Result(cols, rows, sql, params, model, defs)
