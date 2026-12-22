#!/usr/bin/env python3
"""Print the three promised numbers, one row per account per week.

One command reproduces every figure in DIAGNOSIS.md:

    python3 scripts/metrics.py

Loads the CSV snapshots, applies sql/views.sql, and prints alpha_weekly,
beta_weekly and gamma_weekly.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
import load_reference  # noqa: E402

VIEWS_PATH = ROOT / "sql" / "views.sql"


def _print_table(title: str, rows: list[dict]) -> None:
    print(f"\n== {title} ==")
    if not rows:
        print("  (no rows)")
        return
    cols = list(rows[0].keys())
    widths = {c: max(len(c), *(len(str(r[c])) for r in rows)) for c in cols}
    print("  " + "  ".join(c.ljust(widths[c]) for c in cols))
    for r in rows:
        print("  " + "  ".join(str(r[c]).ljust(widths[c]) for c in cols))


def main() -> int:
    db.init_pool()
    db.apply_schema()

    pack = ROOT
    n_req = load_reference.load_requirements(pack / "requirements.csv")
    n_dep = load_reference.load_deployments(pack / "deployments.csv")
    n_msg = load_reference.load_messages(pack / "messages.jsonl")
    n_trc = load_reference.load_agent_traces(pack / "agent_traces.jsonl")
    print(f"reference data: {n_req} requirements, {n_dep} snapshot "
          f"deployments, {n_msg} messages, {n_trc} agent traces")

    with open(VIEWS_PATH) as fh:
        views_sql = fh.read()
    with db.connection() as conn, conn.cursor() as cur:
        cur.execute(views_sql)
        conn.commit()

    for view, title in (
        ("alpha_weekly", "ALPHA — requirements met / raised (%)"),
        ("beta_weekly", "BETA — retained on day 90 (%)"),
        ("gamma_weekly", "GAMMA — interview no-shows (%)"),
    ):
        with db.connection() as conn, conn.cursor() as cur:
            cur.execute(f"SELECT * FROM {view}")
            _print_table(title, list(cur.fetchall()))

    db.close_pool()
    return 0


if __name__ == "__main__":
    sys.exit(main())
