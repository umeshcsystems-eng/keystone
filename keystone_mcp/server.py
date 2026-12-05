"""
Step 6.2: Keystone's read-only MCP server.

MCP (Model Context Protocol) is a standard way to give an AI assistant tools.
This server offers exactly four, and every one of them is read-only:

    list_measures      the certified measures this person may use
    describe_measure   one measure's definition: formula, DAX, SQL, owner
    query_measure      run certified measures, grouped and filtered by catalog dimensions
    search             find measures or jobs by meaning (pgvector)

There is no "run SQL" tool. The model can only choose names from the catalog;
the semantic compiler writes the SQL, the access layer checks the person's
role, the database runs it READ ONLY as keystone_reader, and every call lands
in access.audit_log with channel = 'mcp'.

The tools themselves live in semantic/tools.py, shared with the Claude
assistant (step 6.3), so both doors enforce exactly the same rules.

The server runs as one person, set by --as or the KEYSTONE_USER variable, so a
Claude Desktop configured for Hana gets exactly what Hana's role allows.
"""
from __future__ import annotations

import os

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from semantic import tools

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False,
                            idempotent_hint=True, open_world_hint=False)

INSTRUCTIONS = """\
Keystone is the data warehouse of Ridgeway Automation, a builder of custom machines.
Answer business questions ONLY through these tools, never from memory:
1. call list_measures (or search) to find the certified measure that fits the question;
2. call describe_measure if you need its exact definition or dimensions;
3. call query_measure with catalog names only; dimensions group and filter results.
Quote numbers exactly as returned, name the measure you used, and if a tool says
"Refused", tell the user what their role does not allow instead of guessing."""

server = MCPServer(name="keystone", title="Keystone certified metrics", version="0.6.3",
                   instructions=INSTRUCTIONS)


def _run(name: str, args: dict) -> dict:
    try:
        return tools.call(name, args, os.getenv("KEYSTONE_USER", "umesh"), channel="mcp")
    except tools.ToolRefused as exc:
        raise ToolError(str(exc)) from exc


@server.tool(annotations=READ_ONLY)
def list_measures() -> dict:
    """List the certified measures you may use, and each model's dimensions (group-by and filter columns)."""
    return _run("list_measures", {})


@server.tool(annotations=READ_ONLY)
def describe_measure(name: str) -> dict:
    """Show one certified measure's full definition: description, owner, SQL, DAX and dimensions."""
    return _run("describe_measure", {"name": name})


@server.tool(annotations=READ_ONLY)
def query_measure(measures: list[str], by: list[str] | None = None,
                  where: dict[str, str | list[str]] | None = None,
                  date_from: str | None = None, date_to: str | None = None,
                  limit: int = 100) -> dict:
    """Run one or more certified measures from the same model.

    measures: measure names from list_measures, e.g. ["labor_hours"]
    by: dimensions to group by, e.g. ["team"]
    where: dimension filters, e.g. {"machine_type": "Robotic Cell"} or {"team": ["Quality", "Finance"]}
    date_from / date_to: inclusive dates as YYYY-MM-DD, for models with a time column
    limit: at most 1000 rows
    """
    return _run("query_measure", {"measures": measures, "by": by, "where": where,
                                  "date_from": date_from, "date_to": date_to, "limit": limit})


@server.tool(annotations=READ_ONLY)
def search(question: str, k: int = 5, kind: str | None = None) -> dict:
    """Find certified measures or jobs by meaning. kind: "measure", "job", or omit for both."""
    return _run("search", {"question": question, "k": k, "kind": kind})
