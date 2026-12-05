"""One-off: adds llm_success_time_s / rate_limit_wait_s to a main-run results file from its
per-episode SQLite stores (data/eval/main_<run>_<scenario>.db), for runs graded before
evals/common.py recorded the split. Matches episodes by incident id.

    uv run python -m evals.backfill_latency evals/results/main_<ts>.json
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

from evals.common import _latency_split

ROOT = Path(__file__).resolve().parents[1]


def main(path: str) -> None:
    res = json.loads(Path(path).read_text())
    by_id = {}
    for db in (ROOT / "data" / "eval").glob("main_*.db"):
        for (body,) in sqlite3.connect(db).execute("SELECT body FROM docs WHERE collection = 'incidents'"):
            rec = json.loads(body)
            by_id[rec["id"]] = rec
    n = 0
    for e in res["episodes"]:
        rec = by_id.get(e["incident_id"])
        if rec:
            e.update(_latency_split(rec.get("usage_calls", [])))
            n += 1
    Path(path).write_text(json.dumps(res, indent=2, default=str))
    print(f"backfilled {n}/{len(res['episodes'])} episodes in {path}")


if __name__ == "__main__":
    main(sys.argv[1])
