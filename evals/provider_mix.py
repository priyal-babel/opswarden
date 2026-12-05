"""Per-call provider mix for the main evaluation (reads the per-episode SQLite stores in data/eval/).

    uv run python -m evals.provider_mix
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    calls, by_purpose, eps, docs = Counter(), {}, 0, []
    for db in sorted((ROOT / "data" / "eval").glob("main_*.db")):
        con = sqlite3.connect(db)
        docs.append(con.execute("SELECT count(*) FROM docs").fetchone()[0])
        for (body,) in con.execute("SELECT body FROM docs WHERE collection = 'incidents'"):
            doc = json.loads(body)
            eps += 1
            for c in doc.get("usage_calls", []):
                p = c.get("provider", "?") if c.get("ok", True) else "failed"
                calls[p] += 1
                by_purpose.setdefault(c.get("purpose", "?"), Counter())[p] += 1
    total = sum(calls.values())
    print(f"episodes={eps} calls={total} distinct durable documents per incident: mean {sum(docs) / len(docs):.0f}, max {max(docs)}")
    for p, n in calls.most_common():
        print(f"  {p:8s} {n:5d}  {100 * n / total:.1f}%")
    for purpose, c in sorted(by_purpose.items()):
        print(f"  {purpose:12s} " + ", ".join(f"{k}={v}" for k, v in c.most_common()))


if __name__ == "__main__":
    main()
