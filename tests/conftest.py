import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault(
    "DATABASE_URL", "postgresql://antbox:antbox@localhost:5432/antbox"
)

from fastapi.testclient import TestClient  # noqa: E402

from app import db  # noqa: E402
from app.main import app  # noqa: E402

TABLES = ("events", "dead_letters", "candidate_stage")


def build_pack() -> dict:
    """Rebuild the full dataset from the pack files.

    Wipes every table, loads the CSV/JSONL reference data, applies the
    metric views, then replays every event line through the same
    normalize+store path the webhook endpoint uses. Returns row counts.
    """
    import glob
    import json as _json

    from app import store
    from app.events import EventError, normalize
    from scripts import load_reference

    ALL_TABLES = TABLES + ("requirements", "deployments_snapshot",
                           "messages", "agent_traces")
    with db.connection() as conn, conn.cursor() as cur:
        for table in ALL_TABLES:
            cur.execute(f"TRUNCATE {table} RESTART IDENTITY CASCADE")
        conn.commit()
    db.apply_schema()

    pack = ROOT
    load_reference.load_requirements(pack / "requirements.csv")
    load_reference.load_deployments(pack / "deployments.csv")
    load_reference.load_messages(pack / "messages.jsonl")
    load_reference.load_agent_traces(pack / "agent_traces.jsonl")

    views_sql = (ROOT / "sql" / "views.sql").read_text()
    with db.connection() as conn, conn.cursor() as cur:
        cur.execute(views_sql)
        conn.commit()

    counts = {"stored": 0, "duplicate": 0, "dead_lettered": 0}
    for path in sorted(glob.glob(str(pack / "events" / "*.jsonl"))):
        with open(path, "rb") as fh:
            for line in fh:
                raw = line.strip()
                if not raw:
                    continue
                try:
                    event = normalize(raw)
                except EventError as exc:
                    store.dead_letter(raw, exc.reason)
                    counts["dead_lettered"] += 1
                    continue
                outcome = store.store_event(event)
                counts[outcome if outcome in counts else "stored"] += 1
    return counts


@pytest.fixture(scope="session", autouse=True)
def _database():
    """One real Postgres for the whole session; schema applied once."""
    db.init_pool()
    db.apply_schema()
    yield
    db.close_pool()


@pytest.fixture()
def client():
    with db.connection() as conn, conn.cursor() as cur:
        for table in TABLES:
            cur.execute(f"TRUNCATE {table} RESTART IDENTITY CASCADE")
        conn.commit()
    with TestClient(app) as c:
        yield c


def post(client, payload) -> tuple[int, dict]:
    """POST a dict as JSON, or raw bytes/str verbatim."""
    if isinstance(payload, (bytes, str)):
        body = payload.encode() if isinstance(payload, str) else payload
        resp = client.post("/webhooks/events", content=body,
                           headers={"Content-Type": "application/json"})
    else:
        resp = client.post("/webhooks/events", json=payload)
    try:
        return resp.status_code, resp.json()
    except ValueError:
        return resp.status_code, {}


def v1_event(event_id, etype, candidate, ts, **kw):
    return {
        "event_id": event_id,
        "type": etype,
        "candidate_id": candidate,
        "account": kw.pop("account", "ALPHA"),
        "requirement_id": kw.pop("requirement_id", "R-ALPHA-001"),
        "ts": ts,
        "payload": kw.pop("payload", {}),
        **kw,
    }


def v2_event(eid, etype, candidate, occurred_ms, **kw):
    return {
        "schema_version": 2,
        "id": eid,
        "event_type": etype,
        "occurred_at": occurred_ms,
        "data": {
            "candidate": {"id": candidate},
            "account_code": kw.pop("account", "alpha"),
            "req_id": kw.pop("requirement_id", "R-ALPHA-001"),
            **kw.pop("data", {}),
        },
    }
