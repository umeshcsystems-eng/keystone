"""
Step 7.1 smoke test: drive the web chat end to end against the real warehouse, with a
scripted stand-in for Claude, so it runs in CI without an API key.

    python scripts/web_smoke.py

Checks the page and the API, a streamed answer whose tool call really runs through the
access layer (and is audited as 'web'), a refusal for a role that can't see the data, and
the dashboards: role-locked tiles, certified values and the data-health view.
"""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))     # run from anywhere: repo root on the path

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key-not-used")

import anthropic  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402


class FakeStream:
    def __init__(self, message):
        self.message = message
        texts = [b.text for b in message.content if b.type == "text"]
        self.text_stream = [w + " " for t in texts for w in t.split(" ")]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.message


class FakeClaude:
    """Turn 1: query whatever measure the question names. Turn 2: answer in words."""

    def __init__(self, *args, **kwargs):
        self.messages = self

    def _reply(self, messages):
        last = messages[-1]["content"]
        usage = NS(input_tokens=500, output_tokens=60)
        if isinstance(last, str):
            measure = "po_spend" if "PO" in last else "billed_amount"
            call = NS(type="tool_use", id="t1", name="query_measure",
                      input={"measures": [measure], "by": ["year"]})
            return NS(content=[NS(type="text", text="Let me check."), call], stop_reason="tool_use", usage=usage)
        result = last[0]
        text = ("That data exists, but your role doesn't include it." if result["is_error"]
                else "Here are the yearly totals.\n\n| year | billed |\n|---|---|\n| 2025 | $22,726,800 |"
                     "\n\nMeasure: Billed amount (billed_amount)")
        return NS(content=[NS(type="text", text=text)], stop_reason="end_turn", usage=usage)

    def create(self, **kw):
        return self._reply(kw["messages"])

    def stream(self, **kw):
        return FakeStream(self._reply(kw["messages"]))


def events(response) -> list[tuple[str, dict]]:
    out = []
    for block in response.text.strip().split("\n\n"):
        kind = next(l[7:] for l in block.splitlines() if l.startswith("event: "))
        data = next(l[6:] for l in block.splitlines() if l.startswith("data: "))
        out.append((kind, json.loads(data)))
    return out


def main() -> int:
    anthropic.Anthropic = FakeClaude
    from web.app import app

    failures = []

    def check(ok, label):
        print(f"  {'PASS' if ok else 'FAIL'}  {label}")
        if not ok:
            failures.append(label)

    client = TestClient(app)
    page = client.get("/")
    check(page.status_code == 200 and "Keystone" in page.text and "Independent prototype" in page.text,
          "page loads with the prototype ribbon")
    about = client.get("/api/about").json()
    check("not affiliated" in about["disclaimer"].lower(), "about returns the banner and disclaimer")
    people = client.get("/api/people").json()
    ids = {p["id"] for p in people}
    check({"hana", "umesh"} <= ids and "kenji" not in ids and "jobwatch" not in ids,
          f"people: {len(people)} active, inactive and service accounts hidden")
    check(all(len(p["suggestions"]) == 4 for p in people), "every role has suggested questions")

    ev = events(client.post("/api/chat", json={"user": "hana", "message": "What did we bill each year?",
                                               "conversation": "smoke-1"}))
    kinds = [k for k, _ in ev]
    check("step" in kinds and "text" in kinds and "turn" in kinds and kinds[-1] == "done",
          f"streamed events in order: {sorted(set(kinds))}")
    done = ev[-1][1]
    detail = done["steps"][0]["detail"]
    check(done["steps"][0]["status"] == "ok" and detail["row_count"] == len(detail["rows"]) > 0
          and "semantic.billing" in detail["sql"], "tool ran for real: certified SQL and rows returned")

    ev = events(client.post("/api/chat", json={"user": "hana", "message": "What's our PO spend?",
                                               "conversation": "smoke-2"}))
    steps = ev[-1][1]["steps"]
    check(steps[0]["status"] == "refused", f"finance refused purchasing: {steps[0]['summary'][:60]}")

    bad = client.post("/api/chat", json={"user": "hana", "message": ""})
    check(bad.status_code == 400, "empty question rejected")
    ev = events(client.post("/api/chat", json={"user": "kenji", "message": "hi", "conversation": "x"}))
    check(ev[-1][0] == "error" and "Refused" in ev[-1][1]["message"], "inactive user refused")

    fin = client.get("/api/dashboard/finance", params={"user": "hana"}).json()
    kpis = {t["measure"]: t for t in fin["tiles"] if t["kind"] == "kpi"}
    check(kpis["billed_amount"]["value"] > 0 and not any(t.get("locked") for t in fin["tiles"]),
          f"finance dashboard for hana: {len(fin['tiles'])} tiles, billed {kpis['billed_amount']['value']:,.0f}")
    locked = client.get("/api/dashboard/finance", params={"user": "mika"}).json()["tiles"]
    check(all(t.get("locked") for t in locked) and "sales role" in locked[0]["reason"],
          "finance dashboard for sales: every tile locked, with the reason")
    ops = client.get("/api/dashboard/operations", params={"user": "mika"}).json()["tiles"]
    check(any(t.get("locked") for t in ops) and any(not t.get("locked") for t in ops),
          "operations for sales: jobs tiles shown, labor and purchasing locked")
    health = client.get("/api/health").json()
    check(health["checks"]["fail"] == 0 and health["tests"]["total"] > 0, "data health: checks and tests reported")
    check(client.get("/api/dashboard/nope", params={"user": "hana"}).status_code == 404, "unknown dashboard is a 404")
    y25 = client.get("/api/dashboard/finance", params={"user": "hana", "period": "2025"}).json()
    k25 = {t["measure"]: t for t in y25["tiles"] if t["kind"] == "kpi"}
    monthly = next(t for t in y25["tiles"] if t["title"] == "Billed by month")
    check(0 < k25["billed_amount"]["value"] < kpis["billed_amount"]["value"] and len(monthly["rows"]) == 12
          and "2025" in k25["billed_amount"]["basis"] and "doesn't apply" in k25["projected_margin_pct"]["basis"]
          and "certified" not in k25["billed_amount"]["basis"],
          f"period 2025: billed {k25['billed_amount']['value']:,.0f}, 12 months, snapshot tiles labeled")
    check(client.get("/api/dashboard/finance", params={"user": "hana", "period": "1999x"}).status_code == 400,
          "unknown period rejected")

    from loaders import db
    with db.warehouse() as conn:
        n = conn.execute("SELECT count(*) FROM access.audit_log WHERE channel = 'web'").fetchone()[0]
    check(n >= 2, f"web requests audited with channel 'web' ({n} rows)")

    print(f"\n  {'Web smoke test passed' if not failures else f'{len(failures)} failure(s)'}\n")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
