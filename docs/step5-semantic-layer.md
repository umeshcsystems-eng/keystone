# Step 5: Certified measures, safe queries and semantic search

**Goal:** one trusted definition for every business number, proof that each SQL definition is right, a way to ask for numbers that can't produce unsafe SQL, and search that finds the right measure or job from a plain-English question. This is the foundation the assistant in Step 6 stands on.

## The pieces

| Piece | File | Job |
| --- | --- | --- |
| Semantic models | `011_semantic.sql` | Views that pre-join one fact to its dimensions: `labor`, `purchasing`, `billing`, `jobs`, `job_financials` |
| Measure catalog | `semantic/catalog.toml` | 24 certified measures: name, definition, owner, unit, model, **DAX**, **SQL**, an independent **reference** definition, search keywords |
| Catalog loader | `semantic/catalog.py` | Loads and validates the catalog (unknown model, duplicate name, bad unit fail immediately) |
| Query compiler | `semantic/query.py` | `measures + dimensions + filters` → SQL, from catalog names only; read-only, time-limited, row-limited |
| Parity test | `semantic/parity.py` | Proves every SQL measure equals its reference, in total and grouped by every dimension |
| Embedders | `semantic/embed.py` | `hashing` (offline, deterministic, default, used in CI) or `fastembed` (BGE-small neural model) |
| Sync and search | `semantic/search.py` | Catalog → `semantic.measure_catalog`; measures and jobs → `semantic.documents` with pgvector embeddings; HNSW search with a recall check |

```
python -m semantic list | describe NAME | query ... | parity [--break NAME] | sync | search "..." | recall
```

## DAX to SQL: the translation rules

| DAX | SQL | Why it matters |
| --- | --- | --- |
| `SUM(t[c])` | `SUM(c)` | |
| `COUNTROWS(t)` | `COUNT(*)` | |
| `AVERAGE(t[c])` | `AVG(c)` | Both ignore blanks/NULLs; replacing NULL with 0 would be wrong |
| `CALCULATE(expr, t[c] = TRUE())` | `expr FILTER (WHERE c)` | |
| `NOT ISBLANK(t[c])` | `c IS NOT NULL` | |
| `DIVIDE(a, b)` | `a / NULLIF(b, 0)` | DIVIDE returns blank on zero; plain division would error |
| A ratio measure | `SUM(a) / SUM(b)` at the requested grain | DAX evaluates DIVIDE in each **filter context**, which means dividing that group's totals, never averaging per-row ratios |

The last rule is the one most migrations get wrong: projected margin as an average of job percentages gives 26.8%; the correct ratio of totals gives 28.3%.

## Parity: proving a translation

For each measure, two implementations are compared:

1. **SQL**: the catalog's SQL, run through the real query compiler.
2. **Reference**: plain Python following DAX semantics (SUM, COUNTROWS, AVERAGE ignoring blanks, CALCULATE filters, DIVIDE blank on zero), driven by the measure's declarative `reference` block.

They're compared for the grand total **and grouped by every dimension of the model**: 24 measures, about 6,900 groups, every one equal. A translation that's right in total but wrong per group is still caught.

`--break` swaps in a classic mistake to show parity failing:

| `--break` | Mistake | Effect |
| --- | --- | --- |
| `on_time_delivery_pct` | unknown deliveries counted as late | 35.2% instead of 36.9% |
| `projected_margin_pct` | average of per-job ratios | 26.8% instead of 28.3% |
| `utilization_pct` | forgot to exclude paid time off | lower utilization |
| `avg_days_late` | blanks counted as zero | lateness understated |

For a real migration of a large measure library: translate each measure once, add its reference, and let parity in CI prove it, for every measure and every change.

## The safe query compiler

A question is data, not SQL: `on_time_delivery_pct by vendor_name where item_category = Robot`.

- Every measure and dimension name is checked against the catalog; anything else is refused with the allowed list.
- Every value is a **query parameter**, never pasted into the SQL text.
- Measures from different models in one question are refused (they don't share a grain).
- The query runs in a `READ ONLY` transaction with a 5-second statement timeout and a 1,000-row cap.
- The compiled SQL and parameters are returned with the result, so every answer is auditable.

Tested: `--by "vendor_name; DROP TABLE marts.dim_job"` is refused; a quote-injection value matches nothing and does nothing.

## Semantic search with pgvector

`semantic.documents` holds one document per measure (label, definition, keywords, model, dimensions) and per job (description, machine type, customer, status, PM, value, dates), each with a 384-dimension embedding and an **HNSW** index using cosine distance (`<=>`).

**Two embedders, same 384 dimensions:**

- `hashing` (default): words, word pairs and character fragments hashed into 384 buckets, after stop-word removal and a small domain synonym map (supplier → vendor, profit → margin). Offline and deterministic, so CI can run it. Good for keyword-style questions; weaker on paraphrase.
- `fastembed`: BAAI/bge-small-en-v1.5, a real neural embedding model run locally. `pip install fastembed`, set `EMBEDDER=fastembed`, run `python -m semantic sync`. Handles paraphrases.

**The HNSW lesson.** HNSW is approximate nearest-neighbour search. At its default breadth (`ef_search = 40`) it missed the obvious best match for "how busy is the shop" (utilization, similarity 0.34). An exact scan found it. Raising `ef_search` to 200 makes the index return the exact top results at this size, and `python -m semantic recall` checks that in CI (100% of the exact top 5 across six questions).

## Trade-offs and limits

- **How would a large library of DAX measures be migrated?** Translate each with fixed rules, record the original DAX next to the SQL, add a reference definition, and run parity against both totals and every dimension in CI. The classic failures (ratios averaged, blanks treated as zero, DIVIDE semantics) are exactly what parity catches.
- **Why not let the assistant write SQL?** Because then every answer needs a human to check the SQL. With a compiler over certified measures, the assistant can only ask for things that are already defined, owned and tested; the SQL is generated, parameterised, read-only and logged.
- **Why the hashing embedder?** So CI is deterministic and offline. The embedder is pluggable; for real use I'd use a neural model. The database, index and search code don't change.
- **How do you know vector search works?** Measure it: recall of the HNSW index against an exact scan, on fixed questions, in CI. That's how I found ef_search was too low.
