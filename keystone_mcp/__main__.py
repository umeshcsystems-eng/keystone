"""
Run Keystone's read-only MCP server over stdio.

    python -m keystone_mcp              # as KEYSTONE_USER (default: umesh)
    python -m keystone_mcp --as hana    # as Hana from finance

Claude Desktop, or any MCP client, starts this command and talks to it through
stdin and stdout. Nothing else may print to stdout, or the conversation breaks.
"""
import argparse
import os

parser = argparse.ArgumentParser(prog="python -m keystone_mcp")
parser.add_argument("--as", dest="user", help="run as this person (see: python -m semantic users)")
args = parser.parse_args()
if args.user:
    os.environ["KEYSTONE_USER"] = args.user

from .server import server  # noqa: E402  (import after KEYSTONE_USER is set)

server.run("stdio")
