"""
Command line for the semantic layer.

    python -m semantic list                                   # the certified measures
    python -m semantic describe on_time_delivery_pct          # definition, DAX, SQL, dimensions
    python -m semantic query on_time_delivery_pct --by vendor_name --where item_category=Robot
    python -m semantic parity                                 # prove every SQL measure equals its definition
    python -m semantic parity --break on_time_delivery_pct    # see parity catch a classic mistake
    python -m semantic sync                                   # catalog + search documents -> database
    python -m semantic search "which suppliers deliver late"  # pgvector semantic search
"""
from __future__ import annotations

import argparse
from datetime import date
from decimal import Decimal

from loaders import db

from . import catalog, parity, query, search


def parse_value(text: str):
    if "," in text:
        return [parse_value(t) for t in text.split(",")]
    low = text.lower()
    if low in ("true", "false"):
        return low == "true"
    if text.lstrip("-").isdigit():
        return int(text)
    try:
        return date.fromisoformat(text)
    except ValueError:
        return text


def fmt(v, unit: str | None) -> str:
    if v is None:
        return "-"
    if unit == "ratio":
        return f"{float(v) * 100:.1f}%"
    if unit == "usd":
        return f"${float(v):,.0f}"
    if unit in ("hours", "days"):
        return f"{float(v):,.1f}"
    if isinstance(v, (int, float, Decimal)) and unit == "count":
        return f"{int(v):,}"
    return str(v)


def main() -> None:
    ap = argparse.ArgumentParser(prog="semantic", description="Certified measures and semantic search")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    d = sub.add_parser("describe")
    d.add_argument("name")
    q = sub.add_parser("query")
    q.add_argument("measures", nargs="+")
    q.add_argument("--by", action="append", default=[], help="dimension to group by (repeatable)")
    q.add_argument("--where", action="append", default=[], help="dimension=value[,value] (repeatable)")
    q.add_argument("--from", dest="date_from", type=date.fromisoformat)
    q.add_argument("--to", dest="date_to", type=date.fromisoformat)
    q.add_argument("--limit", type=int, default=50)
    p = sub.add_parser("parity")
    p.add_argument("--break", dest="broken", choices=sorted(parity.CLASSIC_MISTAKES),
                   help="swap in a classic translation mistake to see parity catch it")
    sub.add_parser("sync")
    s = sub.add_parser("search")
    s.add_argument("question")
    s.add_argument("-k", type=int, default=5)
    s.add_argument("--kind", choices=["measure", "job"])
    sub.add_parser("recall", help="check approximate (HNSW) search against an exact scan")
    args = ap.parse_args()

    cat = catalog.load()

    if args.cmd == "list":
        print(f"\n  {'measure':<26}{'model':<16}{'unit':<7}{'owner':<26}label")
        for m in cat.measures.values():
            print(f"  {m.name:<26}{m.model:<16}{m.unit:<7}{m.owner:<26}{m.label}")
        print(f"\n  {len(cat.measures)} certified measures over {len(cat.models)} models\n")

    elif args.cmd == "describe":
        m = cat.measure(args.name)
        model = cat.models[m.model]
        print(f"\n  {m.label}  ({m.name}, v{m.version}, owner: {m.owner})\n  {m.description}\n")
        print(f"  DAX:  {m.dax}\n  SQL:  {m.sql}\n  Model: semantic.{m.model}"
              f"{f'  (date: {model.time_column})' if model.time_column else ''}")
        print(f"  Dimensions: {', '.join(model.dimensions)}\n")

    elif args.cmd == "query":
        where = {}
        for w in args.where:
            k, _, v = w.partition("=")
            where[k.strip()] = parse_value(v.strip())
        with db.warehouse() as conn:
            r = query.run(conn, cat, args.measures, by=args.by, where=where,
                          date_from=args.date_from, date_to=args.date_to, limit=args.limit)
        units = {m["name"]: m["unit"] for m in r.measures}
        print("\n  SQL (compiled from the catalog):\n    " + r.sql.replace("\n", "\n    "))
        print(f"  params: {r.params}\n")
        widths = [max(len(c), *(len(fmt(row[i], units.get(c))) for row in r.rows)) if r.rows else len(c)
                  for i, c in enumerate(r.columns)]
        print("  " + "  ".join(c.ljust(w) for c, w in zip(r.columns, widths)))
        for row in r.rows:
            print("  " + "  ".join(fmt(v, units.get(c)).ljust(w) for v, c, w in zip(row, r.columns, widths)))
        print(f"\n  {len(r.rows)} row(s)\n")

    elif args.cmd == "parity":
        with db.warehouse() as conn:
            report = parity.run(conn, cat, broken=args.broken)
        parity.print_report(report)
        if any(r["mismatches"] for r in report):
            raise SystemExit(1)

    elif args.cmd == "sync":
        with db.warehouse() as conn:
            r = search.sync(conn, cat)
        print(f"\n  Synced {r['measures']} measures and {r['documents']} search documents "
              f"(embedder: {r['embedder']})\n")

    elif args.cmd == "search":
        with db.warehouse() as conn:
            hits = search.search(conn, args.question, k=args.k, kind=args.kind)
        print(f"\n  {'similarity':>10}  {'kind':<8}{'ref':<26}title")
        for h in hits:
            print(f"  {h['similarity']:>10.3f}  {h['kind']:<8}{h['ref']:<26}{h['title'][:60]}")
        print()


    if args.cmd == "recall":
        with db.warehouse() as conn:
            r = search.check_recall(conn)
        print(f"\n  HNSW recall vs exact scan (top 5, {len(search.RECALL_QUESTIONS)} questions): {r:.0%}\n")
        if r < 0.95:
            raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError) as exc:          # bad measure, dimension or value: explain, don't crash
        raise SystemExit(f"\n  Refused: {exc.args[0] if exc.args else exc}\n")
