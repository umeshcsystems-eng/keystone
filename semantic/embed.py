"""
Embedders turn text into a 384-number vector so similar meanings land close
together; pgvector then finds the nearest vectors to a question.

Two interchangeable embedders (set EMBEDDER to choose):

  hashing   (default) deterministic, offline, no downloads. Hashes words, word
            pairs and character fragments into 384 buckets, after mapping
            common synonyms to one word (supplier -> vendor, profit -> margin).
            Good for keyword-style questions; used in CI.
  fastembed BAAI/bge-small-en-v1.5, a real neural embedding model (384 dims),
            run locally with `pip install fastembed`. Understands paraphrases.

Both produce 384 dimensions, so the database column and index don't change.
Documents must be re-synced after switching (`python -m semantic sync`),
because vectors from different models aren't comparable.
"""
from __future__ import annotations

import hashlib
import math
import os
import re

DIMS = 384

SYNONYMS = {
    "supplier": "vendor", "suppliers": "vendor", "vendors": "vendor", "delivery": "deliver",
    "deliveries": "deliver", "delivered": "deliver", "delay": "late", "delays": "late", "delayed": "late",
    "lateness": "late", "punctual": "ontime", "profit": "margin", "profitability": "margin",
    "profitable": "margin", "invoice": "bill", "invoices": "bill", "invoiced": "bill", "billing": "bill",
    "billed": "bill", "payment": "pay", "payments": "pay", "paid": "pay", "spend": "cost", "spent": "cost",
    "costs": "cost", "machines": "job", "machine": "job", "projects": "job", "project": "job", "jobs": "job",
    "hours": "hour", "staff": "employee", "people": "employee", "employees": "employee",
    "utilisation": "utilization", "busy": "utilization", "overrun": "erosion", "overruns": "erosion",
    "money": "margin", "earn": "margin", "earning": "margin", "earnings": "margin", "losing": "erosion",
    "cash": "pay", "collect": "collected", "collections": "collected", "backlog": "unbilled",
    "workload": "utilization", "capacity": "utilization",
}


STOPWORDS = {"a", "an", "the", "is", "are", "was", "were", "be", "we", "our", "us", "on", "in", "of", "for",
             "to", "and", "or", "how", "what", "which", "who", "do", "does", "did", "have", "has", "much",
             "many", "it", "this", "that", "with", "by", "from", "at", "as", "making", "show", "me", "give"}


def _tokens(text: str) -> list[str]:
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOPWORDS]
    out = []
    for w in words:
        w = SYNONYMS.get(w, w)
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


class HashingEmbedder:
    name = "hashing-384"

    def _vector(self, text: str) -> list[float]:
        v = [0.0] * DIMS
        toks = _tokens(text)
        feats = [(t, 1.0) for t in toks]
        feats += [(f"{a}_{b}", 0.6) for a, b in zip(toks, toks[1:])]
        feats += [(f"#{t[i:i + 4]}", 0.25) for t in toks if len(t) > 4 for i in range(len(t) - 3)]
        for f, w in feats:
            h = int.from_bytes(hashlib.md5(f.encode()).digest()[:8], "big")
            v[h % DIMS] += w if (h >> 20) & 1 else -w
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def query(self, text: str) -> list[float]:
        return self._vector(text)


class FastEmbedder:
    name = "fastembed-bge-small-en-v1.5"

    def __init__(self):
        from fastembed import TextEmbedding       # optional dependency
        self.model = TextEmbedding("BAAI/bge-small-en-v1.5")

    def documents(self, texts: list[str]) -> list[list[float]]:
        return [list(map(float, v)) for v in self.model.passage_embed(texts)]

    def query(self, text: str) -> list[float]:
        return list(map(float, next(iter(self.model.query_embed([text])))))


def get_embedder():
    choice = os.getenv("EMBEDDER", "hashing").lower()
    if choice == "fastembed":
        return FastEmbedder()
    if choice == "hashing":
        return HashingEmbedder()
    raise ValueError(f"EMBEDDER must be 'hashing' or 'fastembed', not '{choice}'")


def to_pgvector(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"
