"""Write-side storage: events, dead letters, candidate stages."""

from __future__ import annotations

import hashlib
import json

import psycopg
from psycopg.types.json import Jsonb

from . import db
from .events import STAGE_RANK, NormalizedEvent

INSERT_EVENT = """
INSERT INTO events (
    event_id, schema_version, event_type, raw_type, candidate_id,
    account, requirement_id, occurred_at, data, raw
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (event_id) DO NOTHING
RETURNING event_id
"""

INSERT_DEAD_LETTER = """
INSERT INTO dead_letters (body_hash, reason, raw_body)
VALUES (%s, %s, %s)
ON CONFLICT (body_hash) DO NOTHING
RETURNING id
"""

# The WHERE clause makes the stage update monotonic in
# (occurred_at, event_id) regardless of the order events arrive in.
UPSERT_STAGE = """
INSERT INTO candidate_stage
    (candidate_id, stage, stage_event_id, stage_occurred_at)
VALUES (%s, %s, %s, %s)
ON CONFLICT (candidate_id) DO UPDATE SET
    stage             = EXCLUDED.stage,
    stage_event_id    = EXCLUDED.stage_event_id,
    stage_occurred_at = EXCLUDED.stage_occurred_at,
    updated_at        = now()
WHERE (EXCLUDED.stage_occurred_at, EXCLUDED.stage_event_id)
   > (candidate_stage.stage_occurred_at, candidate_stage.stage_event_id)
"""


def store_event(event: NormalizedEvent) -> str:
    """Insert one normalized event.

    Returns "stored" for a new row, "duplicate" if the event_id was
    already present (replays are safe — the row is left untouched).
    """
    with db.connection() as conn, conn.cursor() as cur:
        cur.execute(
            INSERT_EVENT,
            (
                event.event_id,
                event.schema_version,
                event.event_type,
                event.raw_type,
                event.candidate_id,
                event.account,
                event.requirement_id,
                event.occurred_at,
                Jsonb(event.data),
                Jsonb(event.raw),
            ),
        )
        inserted = cur.fetchone() is not None

        if inserted and STAGE_RANK.get(event.event_type):
            cur.execute(
                UPSERT_STAGE,
                (
                    event.candidate_id,
                    event.event_type,
                    event.event_id,
                    event.occurred_at,
                ),
            )
        conn.commit()
    return "stored" if inserted else "duplicate"


def dead_letter(raw_body: bytes, reason: str) -> str:
    """Record a rejected payload. Idempotent via body_hash so replaying
    the pack does not pile up duplicate dead letters."""
    body_hash = hashlib.sha256(raw_body).hexdigest()
    text = raw_body.decode("utf-8", errors="replace")
    with db.connection() as conn, conn.cursor() as cur:
        cur.execute(INSERT_DEAD_LETTER, (body_hash, reason, text))
        inserted = cur.fetchone() is not None
        conn.commit()
    return "dead_lettered" if inserted else "dead_letter_duplicate"


def stage_for(candidate_id: str) -> dict | None:
    with db.connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM candidate_stage WHERE candidate_id = %s",
            (candidate_id,),
        )
        return cur.fetchone()


def count_rows(table: str) -> int:
    """Cheap row count for tests/diagnostics. `table` is internal-only."""
    if table not in {"events", "dead_letters", "candidate_stage"}:
        raise ValueError(table)
    with db.connection() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT count(*) AS n FROM {table}")
        return cur.fetchone()["n"]
