"""
The four read-only tools, written once and offered through two doors:
the MCP server (step 6.2) and the Claude assistant (step 6.3).

    list_measures      the certified measures this person may use
    describe_measure   one measure's definition: formula, DAX, SQL, owner
    query_measure      run certified measures, grouped and filtered by catalog dimensions
    search             find measures or jobs by meaning (pgvector)

Every call goes through semantic.access, so the role check, the read-only
database role and the audit log apply no matter which door it came through.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from loaders import db

from . import access, catalog

CAT = catalog.load()


class ToolRefused(Exception):
    """A request the rules don't allow, or one that doesn't fit the catalog. Shown to the model."""


SPECS = [
    {
        "name": "list_measures",
        "description": "List the certified measures the current user may use, with each model's "
                       "dimensions (the columns you can group by and filter on).",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "describe_measure",
        "description": "Show one certified measure's full definition: description, owner, SQL, DAX, "
                       "and the dimensions you can group or filter it by.",
        "input_schema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
    },
    {
        "name": "query_measure",
        "description": "Run one or more certified measures from the same model. Use only measure and "
                       "dimension names returned by the other tools.",
        "input_schema": {
            "type": "object",
            "properties": {
                "measures": {"type": "array", "items": {"type": "string"}, "minItems": 1,
                             "description": 'measure names, e.g. ["labor_hours"]'},
                "by": {"type": "array", "items": {"type": "string"},
                       "description": 'dimensions to group by, e.g. ["team"]'},
                "where": {"type": "object",
                          "additionalProperties": {"anyOf": [{"type": "string"}, {"type": "number"},
                                                             {"type": "array", "items": {"type": "string"}}]},
                          "description": 'dimension filters, e.g. {"machine_type": "Robotic Cell"}'},
                "date_from": {"type": "string", "description": "inclusive start date, YYYY-MM-DD"},
                "date_to": {"type": "string", "description": "inclusive end date, YYYY-MM-DD"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 1000},
            },
            "required": ["measures"],
        },
    },
    {
        "name": "search",
        "description": "Find certified measures or jobs by meaning, e.g. 'which suppliers deliver late'.",
        "input_schema": {
            "type": "object",
            "properties": {"question": {"type": "string"},
                           "k": {"type": "integer", "minimum": 1, "maximum": 20},
                           "kind": {"type": "string", "enum": ["measure", "job"]}},
            "required": ["question"],
        },
    },
]
NAMES = {s["name"] for s in SPECS}


def _plain(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, date):
        return v.isoformat()
    return v


def _date(value: str | None, label: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ToolRefused(f"Refused: {label} must look like 2026-01-31") from exc


def call(name: str, args: dict, user: str, channel: str) -> dict:
    """Run one tool for one person. Raises ToolRefused with a readable reason."""
    if name not in NAMES:
        raise ToolRefused(f"Refused: unknown tool '{name}'")
    args = args or {}
    try:
        with db.warehouse() as conn:
            if name == "list_measures":
                return access.catalog_for(conn, CAT, user, channel=channel)
            if name == "describe_measure":
                return access.describe(conn, CAT, user, str(args.get("name", "")), channel=channel)
            if name == "query_measure":
                r = access.ask(conn, CAT, user, list(args.get("measures") or []),
                               by=args.get("by") or None, where=args.get("where") or None,
                               date_from=_date(args.get("date_from"), "date_from"),
                               date_to=_date(args.get("date_to"), "date_to"),
                               limit=max(1, min(int(args.get("limit") or 100), 1000)), channel=channel)
                return {"measures": r.measures, "model": r.model, "sql": r.sql,
                        "params": [_plain(p) for p in r.params], "columns": r.columns,
                        "rows": [[_plain(v) for v in row] for row in r.rows], "row_count": len(r.rows)}
            kind = args.get("kind")
            if kind not in (None, "measure", "job"):
                raise ToolRefused("Refused: kind must be 'measure', 'job' or omitted")
            hits = access.find(conn, CAT, user, str(args.get("question", "")),
                               k=max(1, min(int(args.get("k") or 5), 20)), kind=kind, channel=channel)
            return {"results": [{**h, "similarity": round(float(h["similarity"]), 3)} for h in hits]}
    except access.AccessDenied as exc:
        raise ToolRefused(f"Refused: {exc}") from exc
    except (KeyError, ValueError) as exc:
        raise ToolRefused(f"Refused: {exc.args[0] if exc.args else exc}") from exc
