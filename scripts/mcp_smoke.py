"""
Step 6.2 smoke test: start the MCP server exactly the way Claude Desktop does
(a subprocess talking over stdin/stdout) and call every tool.

    python scripts/mcp_smoke.py            # runs as hana (finance): her allowed and refused calls

Exits 1 if any tool misbehaves, so CI can run it.
"""
import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters

EXPECTED_TOOLS = {"list_measures", "describe_measure", "query_measure", "search"}


def payload(result) -> dict:
    if result.structured_content is not None:
        data = result.structured_content
        return data.get("result", data) if isinstance(data, dict) else data
    return json.loads(result.content[0].text)


def text(result) -> str:
    return " ".join(getattr(c, "text", "") for c in result.content)


async def main(user: str) -> int:
    params = StdioServerParameters(command=sys.executable, args=["-m", "keystone_mcp", "--as", user],
                                   env={**os.environ})
    failures = []

    def check(ok: bool, label: str):
        print(f"  {'PASS' if ok else 'FAIL'}  {label}")
        if not ok:
            failures.append(label)

    async with Client(params) as client:
        tools = await client.list_tools()
        names = {t.name for t in tools.tools}
        check(names == EXPECTED_TOOLS, f"exactly four tools: {sorted(names)}")
        check(all(t.annotations and t.annotations.read_only_hint for t in tools.tools),
              "every tool is marked read-only")

        cat = payload(await client.call_tool("list_measures", {}))
        mine = [m["name"] for m in cat["measures"]]
        check(cat["user"] == user and len(mine) > 0, f"list_measures as {user}: {len(mine)} measures")

        card = payload(await client.call_tool("describe_measure", {"name": "billed_amount"}))
        check("sql" in card and "dax" in card, f"describe_measure billed_amount: {card.get('label')}")

        r = await client.call_tool("query_measure", {"measures": ["billed_amount"], "by": ["year"]})
        data = payload(r)
        check(not r.is_error and data["row_count"] > 0,
              f"query_measure billed_amount by year: {data.get('row_count')} rows")
        for row in data.get("rows", [])[:3]:
            print(f"          {row}")

        r = await client.call_tool("query_measure", {"measures": ["po_spend"]})
        check(r.is_error and "Refused" in text(r), f"po_spend refused for {user}: {text(r)[:90]}")

        r = await client.call_tool("query_measure", {"measures": ["billed_amount"],
                                                     "by": ["customer_name; DROP TABLE marts.dim_job"]})
        check(r.is_error and "Refused" in text(r), "injection in a dimension name refused")

        hits = payload(await client.call_tool("search", {"question": "how much have we billed", "k": 3}))
        refs = [h["ref"] for h in hits["results"]]
        check(len(refs) > 0, f"search: {refs}")

    print(f"\n  {'MCP smoke test passed' if not failures else f'{len(failures)} failure(s)'}\n")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main("hana")))
