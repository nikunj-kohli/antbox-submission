#!/usr/bin/env python3
"""Load the CSV snapshots (requirements.csv, deployments.csv) into Postgres.

These are point-in-time exports, not webhook events, so they bypass the
endpoint and go straight into their reference tables. Idempotent: rows are
upserted by primary key, so re-running is safe.

Usage: python3 scripts/load_reference.py [--pack DIR]
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import psycopg.types.json

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402

Jsonb = psycopg.types.json.Jsonb


def _opt(value: str):
    value = (value or "").strip()
    return value or None


def load_requirements(path: Path) -> int:
    rows = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            rows.append((
                r["requirement_id"].strip(),
                r["account"].strip().upper(),
                r["role"].strip(),
                int(r["headcount"]),
                r["min_cgpa"],
                r["raised_at"].strip(),
                r["status"].strip().lower(),
            ))
    with db.connection() as conn, conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO requirements
                (requirement_id, account, role, headcount, min_cgpa,
                 raised_at, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (requirement_id) DO UPDATE SET
                account = EXCLUDED.account,
                role = EXCLUDED.role,
                headcount = EXCLUDED.headcount,
                min_cgpa = EXCLUDED.min_cgpa,
                raised_at = EXCLUDED.raised_at,
                status = EXCLUDED.status
            """,
            rows,
        )
        conn.commit()
    return len(rows)


def load_deployments(path: Path) -> int:
    rows = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            rows.append((
                r["deployment_id"].strip(),
                r["candidate_id"].strip(),
                r["account"].strip().upper(),
                _opt(r.get("role")),
                r["start_date"].strip(),
                _opt(r.get("end_date")),
                int(r["sprint_score"]) if _opt(r.get("sprint_score")) else None,
            ))
    with db.connection() as conn, conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO deployments_snapshot
                (deployment_id, candidate_id, account, role, start_date,
                 end_date, sprint_score)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (deployment_id) DO UPDATE SET
                candidate_id = EXCLUDED.candidate_id,
                account = EXCLUDED.account,
                role = EXCLUDED.role,
                start_date = EXCLUDED.start_date,
                end_date = EXCLUDED.end_date,
                sprint_score = EXCLUDED.sprint_score
            """,
            rows,
        )
        conn.commit()
    return len(rows)


def _load_jsonl(path: Path, table: str, columns: list[str],
                extract) -> int:
    rows = []
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rows.append(extract(json.loads(line)))
    if not rows:
        return 0
    cols = ", ".join(columns)
    placeholders = ", ".join(["%s"] * len(columns))
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in columns
                        if c != columns[0])
    with db.connection() as conn, conn.cursor() as cur:
        cur.executemany(
            f"INSERT INTO {table} ({cols}) VALUES ({placeholders}) "
            f"ON CONFLICT ({columns[0]}) DO UPDATE SET {updates}",
            rows,
        )
        conn.commit()
    return len(rows)


def load_messages(path: Path) -> int:
    def extract(m):
        return (
            m.get("message_id"), m.get("channel"), m.get("recipient_type"),
            m.get("recipient_id"), _opt(m.get("account")) and m["account"].upper(),
            _opt(m.get("requirement_id")), m.get("template"),
            m.get("sent_at"), _opt(m.get("recipient_timezone")),
            m.get("delivery_status"), _opt(m.get("error")),
        )
    return _load_jsonl(
        path, "messages",
        ["message_id", "channel", "recipient_type", "recipient_id", "account",
         "requirement_id", "template", "sent_at", "recipient_timezone",
         "delivery_status", "error"],
        extract,
    )


def load_agent_traces(path: Path) -> int:
    def extract(t):
        return (
            t.get("run_id"), t.get("started_at"),
            (t.get("account") or "").upper(), t.get("requirement_id"),
            t.get("model"),
            Jsonb(t.get("input") or {}),
            Jsonb(t.get("tool_calls") or []),
            Jsonb(t.get("final") or []),
            t.get("latency_ms"),
            Jsonb(t.get("tokens") or {}),
        )
    return _load_jsonl(
        path, "agent_traces",
        ["run_id", "started_at", "account", "requirement_id", "model",
         "input", "tool_calls", "final", "latency_ms", "tokens"],
        extract,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", default=str(ROOT),
                        help="directory containing the CSV files")
    args = parser.parse_args()
    pack = Path(args.pack)

    db.init_pool()
    db.apply_schema()

    n_req = load_requirements(pack / "requirements.csv")
    n_dep = load_deployments(pack / "deployments.csv")
    n_msg = load_messages(pack / "messages.jsonl")
    n_trc = load_agent_traces(pack / "agent_traces.jsonl")
    print(f"loaded {n_req} requirements, {n_dep} snapshot deployments, "
          f"{n_msg} messages, {n_trc} agent traces")
    db.close_pool()
    return 0


if __name__ == "__main__":
    sys.exit(main())
