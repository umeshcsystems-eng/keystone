"""
Sync the catalog into the database, build the searchable documents, and
search them with pgvector.

  sync    measure_catalog <- catalog.toml (measures removed from the file are
          removed from the table); documents <- one per measure and one per job,
          embedded with the configured embedder
  search  embed the question, return the nearest documents by cosine distance
"""
from __future__ import annotations

import psycopg

from .catalog import Catalog
from .embed import get_embedder, to_pgvector

EF_SEARCH = 200


def sync(conn: psycopg.Connection, cat: Catalog) -> dict:
    embedder = get_embedder()
    with conn.transaction():
        conn.execute("DELETE FROM semantic.measure_catalog WHERE NOT (name = ANY(%s))", (list(cat.measures),))
        for m in cat.measures.values():
            conn.execute("""
                INSERT INTO semantic.measure_catalog
                    (name, label, model, description, unit, owner, sql_expression, dax, dimensions, certified, version)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (name) DO UPDATE SET label = EXCLUDED.label, model = EXCLUDED.model,
                    description = EXCLUDED.description, unit = EXCLUDED.unit, owner = EXCLUDED.owner,
                    sql_expression = EXCLUDED.sql_expression, dax = EXCLUDED.dax, dimensions = EXCLUDED.dimensions,
                    certified = EXCLUDED.certified, version = EXCLUDED.version, synced_at = now()""",
                (m.name, m.label, m.model, m.description, m.unit, m.owner, m.sql, m.dax,
                 list(cat.models[m.model].dimensions), m.certified, m.version))

        docs = []
        for m in cat.measures.values():
            model = cat.models[m.model]
            docs.append((f"measure:{m.name}", "measure", m.name, m.label,
                         f"{m.label}. {m.description} Also called: {m.keywords}. "
                         f"Model: {m.model} ({model.description}) Can be broken down by: {', '.join(model.dimensions)}."))
        for j in conn.execute("""SELECT job_number, description, machine_type, customer_name, industry, status, pm_name,
                                        contract_value, po_received_date, promised_ship_date, actual_ship_date
                                 FROM marts.dim_job""").fetchall():
            (num, desc, mtype, cust, ind, status, pm, value, po, promised, shipped) = j
            docs.append((f"job:{num}", "job", num, f"{num} {desc}",
                         f"Job {num}: {desc}. Machine type {mtype}. Customer {cust} ({ind}). Status {status}. "
                         f"Project manager {pm}. Contract value ${value:,.0f}. PO received {po}, promised ship "
                         f"{promised}, shipped {shipped or 'not yet'}."))
        vectors = embedder.documents([d[4] for d in docs])
        conn.execute("DELETE FROM semantic.documents WHERE NOT (doc_id = ANY(%s))", ([d[0] for d in docs],))
        with conn.cursor() as cur:
            cur.executemany("""
                INSERT INTO semantic.documents (doc_id, kind, ref, title, body, embedder, embedding)
                VALUES (%s, %s, %s, %s, %s, %s, %s::vector)
                ON CONFLICT (doc_id) DO UPDATE SET title = EXCLUDED.title, body = EXCLUDED.body,
                    embedder = EXCLUDED.embedder, embedding = EXCLUDED.embedding, updated_at = now()""",
                [(*d, embedder.name, to_pgvector(v)) for d, v in zip(docs, vectors)])
    return {"measures": len(cat.measures), "documents": len(docs), "embedder": embedder.name}


def search(conn: psycopg.Connection, question: str, k: int = 5, kind: str | None = None) -> list[dict]:
    embedder = get_embedder()
    stored = {r[0] for r in conn.execute("SELECT DISTINCT embedder FROM semantic.documents").fetchall()}
    if stored and stored != {embedder.name}:
        raise SystemExit(f"Documents were embedded with {', '.join(stored)} but EMBEDDER is {embedder.name}. "
                         "Run: python -m semantic sync")
    q = to_pgvector(embedder.query(question))
    with conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        conn.execute("SET LOCAL ROLE keystone_reader")
        # HNSW is APPROXIMATE nearest-neighbour search. At the default breadth
        # (ef_search = 40) it missed obvious best matches in testing; 200 gives
        # the same top results as an exact scan (see check_recall) at this size.
        conn.execute(f"SET LOCAL hnsw.ef_search = {EF_SEARCH}")
        rows = conn.execute("""
            SELECT kind, ref, title, 1 - (embedding <=> %s::vector) AS similarity
            FROM semantic.documents
            WHERE %s::text IS NULL OR kind = %s
            ORDER BY embedding <=> %s::vector
            LIMIT %s""", (q, kind, kind, q, k)).fetchall()
    return [{"kind": r[0], "ref": r[1], "title": r[2], "similarity": float(r[3])} for r in rows]


RECALL_QUESTIONS = ["which suppliers deliver late", "are we making money on jobs", "how busy is the shop",
                    "how much cash have we collected", "battery testing machine", "jobs costing more than quoted"]


def check_recall(conn: psycopg.Connection, k: int = 5) -> float:
    """Share of the exact top-k that the HNSW search also returns, over a fixed set of questions."""
    embedder, hits, total = get_embedder(), 0, 0
    for question in RECALL_QUESTIONS:
        approx = {h["ref"] for h in search(conn, question, k)}
        q = to_pgvector(embedder.query(question))
        with conn.transaction():
            conn.execute("SET LOCAL enable_indexscan = off")          # force an exact scan
            exact = {r[0] for r in conn.execute(
                "SELECT ref FROM semantic.documents ORDER BY embedding <=> %s::vector LIMIT %s", (q, k)).fetchall()}
        hits, total = hits + len(approx & exact), total + len(exact)
    return hits / total if total else 1.0
