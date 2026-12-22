"""Webhook ingestion: both schemas, idempotency, dead letters, stages."""

import json

from app import store
from tests.conftest import post, v1_event, v2_event


def test_health_ok(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["db"] == "up"


def test_v1_event_stored(client):
    status, body = post(client, v1_event(
        "evt_t1", "application_received", "C_TEST1",
        "2026-10-05T10:00:00+05:30"))
    assert status == 200 and body["status"] == "stored"
    assert store.count_rows("events") == 1


def test_v2_event_stored_and_type_mapped(client):
    # interview.completed is the v2 spelling of interview_attended.
    status, body = post(client, v2_event(
        "evt_t2", "interview.completed", "C_TEST2", 1791000000000))
    assert status == 200 and body["event_type"] == "interview_attended"
    with store.db.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT schema_version, event_type, account FROM events")
        row = cur.fetchone()
    assert row["schema_version"] == 2
    assert row["event_type"] == "interview_attended"
    assert row["account"] == "ALPHA"  # 'alpha' normalized to upper case


def test_duplicate_event_id_is_idempotent(client):
    event = v1_event("evt_dup", "sprint_submitted", "C_TEST3",
                     "2026-10-05T10:00:00+05:30")
    post(client, event)
    status, body = post(client, event)
    assert status == 200 and body["status"] == "duplicate"
    assert store.count_rows("events") == 1


def test_invalid_json_goes_to_dead_letter(client):
    status, body = post(client, '{"event_id": "evt_bad", "type": "sprint')
    assert status == 400
    assert body["status"] == "dead_lettered"
    assert body["reason"] == "invalid_json"
    assert store.count_rows("dead_letters") == 1
    assert store.count_rows("events") == 0


def test_unparseable_timestamp_dead_lettered(client):
    # 'yesterday' and '32/10/2026' both exist in the real pack.
    for ts in ("yesterday", "32/10/2026 10:00", ""):
        status, body = post(client, v1_event(
            f"evt_ts_{ts or 'empty'}", "sprint_submitted", "C_TEST4", ts))
        assert status == 400
        assert body["reason"] == "invalid_ts"
    assert store.count_rows("dead_letters") == 3


def test_missing_candidate_id_dead_lettered(client):
    event = v1_event("evt_nocand", "offer_sent", "C_X",
                     "2026-10-05T10:00:00+05:30")
    event["candidate_id"] = None
    status, body = post(client, event)
    assert status == 400 and body["reason"] == "missing_candidate_id"


def test_missing_event_id_dead_lettered(client):
    event = v1_event("evt_x", "offer_sent", "C_TEST5",
                     "2026-10-05T10:00:00+05:30")
    del event["event_id"]
    status, body = post(client, event)
    assert status == 400 and body["reason"] == "missing_event_id"


def test_unrecognized_schema_dead_lettered(client):
    status, body = post(client, {"hello": "world"})
    assert status == 400 and body["reason"] == "unrecognized_schema"


def test_dead_letter_replay_is_idempotent(client):
    bad = '{"broken": true'
    post(client, bad)
    status, body = post(client, bad)
    assert body["status"] == "dead_letter_duplicate"
    assert store.count_rows("dead_letters") == 1


def test_unknown_event_type_stored_but_never_sets_stage(client):
    # interview.feedback_added exists in schema v2 but is not a pipeline
    # stage; it must be stored without touching candidate_stage.
    status, _ = post(client, v2_event(
        "evt_fb", "interview.feedback_added", "C_TEST6", 1791000000000))
    assert status == 200
    assert store.count_rows("events") == 1
    assert store.stage_for("C_TEST6") is None


def test_stage_is_latest_occurred_at_not_latest_arrival(client):
    # Deployed at t2 arrives BEFORE an older shortlist at t1.
    # Stage must stay 'deployed' — arrival order is meaningless.
    post(client, v1_event("evt_late_deploy", "deployed", "C_TEST7",
                          "2026-10-20T10:00:00+05:30"))
    post(client, v1_event("evt_old_shortlist", "shortlisted", "C_TEST7",
                          "2026-10-10T10:00:00+05:30"))
    stage = store.stage_for("C_TEST7")
    assert stage["stage"] == "deployed"
    assert stage["stage_event_id"] == "evt_late_deploy"


def test_stage_regresses_when_newer_event_is_earlier_rank(client):
    # Candidates re-enter the pipeline for new requirements (seen in the
    # real data). A newer application_received after deployment means the
    # candidate is back at 'application_received' — the rule is latest
    # event wins, not highest rank ever reached.
    post(client, v1_event("evt_dep", "deployed", "C_TEST8",
                          "2026-10-20T10:00:00+05:30"))
    post(client, v1_event("evt_reapply", "application_received", "C_TEST8",
                          "2026-11-01T10:00:00+05:30"))
    assert store.stage_for("C_TEST8")["stage"] == "application_received"


def test_stage_tie_broken_by_event_id(client):
    ts = "2026-10-10T10:00:00+05:30"
    post(client, v1_event("evt_a", "interview_scheduled", "C_TEST9", ts))
    post(client, v1_event("evt_b", "shortlisted", "C_TEST9", ts))
    # Same occurred_at -> greatest event_id wins, deterministically,
    # independent of arrival order.
    assert store.stage_for("C_TEST9")["stage_event_id"] == "evt_b"


def test_out_of_order_replay_gives_same_stage(client):
    events = [
        v1_event("evt_o1", "application_received", "C_TEST10",
                 "2026-10-05T10:00:00+05:30"),
        v2_event("evt_o2", "sprint.submitted", "C_TEST10", 1792000000000),
        v1_event("evt_o3", "interview_attended", "C_TEST10",
                 "2026-10-12T10:00:00+05:30"),
        v2_event("evt_o4", "offer.sent", "C_TEST10", 1793000000000),
    ]

    def run(order):
        with store.db.connection() as conn, conn.cursor() as cur:
            for t in ("events", "dead_letters", "candidate_stage"):
                cur.execute(f"TRUNCATE {t} RESTART IDENTITY CASCADE")
            conn.commit()
        for e in order:
            post(client, e)
        with store.db.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM candidate_stage ORDER BY candidate_id")
            rows = [dict(r) for r in cur.fetchall()]
        # updated_at is wall-clock; everything else must be identical.
        for row in rows:
            row.pop("updated_at")
        return rows

    forward = run(events)
    shuffled = run(list(reversed(events)))
    assert forward == shuffled
    assert forward[0]["stage"] == "offer_sent"


def test_payload_roundtrip(client):
    event = v1_event("evt_pay", "sprint_submitted", "C_TEST11",
                     "2026-10-05T10:00:00+05:30",
                     payload={"score": 91, "nested": {"a": [1, 2]}})
    post(client, event)
    with store.db.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT data, raw FROM events WHERE event_id='evt_pay'")
        row = cur.fetchone()
    assert row["data"]["score"] == 91
    assert row["raw"]["event_id"] == "evt_pay"


def test_naive_timestamp_assumed_utc(client):
    status, _ = post(client, v1_event(
        "evt_naive", "shortlisted", "C_TEST12", "2026-10-10T10:00:00"))
    assert status == 200
    with store.db.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT occurred_at FROM events WHERE event_id='evt_naive'")
        row = cur.fetchone()
    assert row["occurred_at"].utcoffset().total_seconds() == 0
