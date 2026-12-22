-- AntBox Deployment Desk schema.
-- Applied idempotently on service startup.

CREATE TABLE IF NOT EXISTS events (
    event_id        text PRIMARY KEY,
    schema_version  smallint NOT NULL,
    event_type      text NOT NULL,          -- canonical name (v2 types mapped)
    raw_type        text NOT NULL,          -- type string exactly as sent
    candidate_id    text NOT NULL,
    account         text,                   -- upper-cased partner code
    requirement_id  text,
    occurred_at     timestamptz NOT NULL,   -- when the thing happened (UTC)
    received_at     timestamptz NOT NULL DEFAULT now(),  -- when we stored it
    data            jsonb NOT NULL DEFAULT '{}',
    raw             jsonb NOT NULL
);

CREATE INDEX IF NOT EXISTS events_candidate_idx ON events (candidate_id);
CREATE INDEX IF NOT EXISTS events_occurred_idx ON events (occurred_at);
CREATE INDEX IF NOT EXISTS events_type_idx ON events (event_type);

-- Malformed payloads land here instead of crashing the endpoint or being
-- silently dropped. body_hash makes dead-lettering idempotent under replay.
CREATE TABLE IF NOT EXISTS dead_letters (
    id           bigserial PRIMARY KEY,
    body_hash    text NOT NULL UNIQUE,
    reason       text NOT NULL,
    raw_body     text NOT NULL,
    received_at  timestamptz NOT NULL DEFAULT now()
);

-- Current pipeline stage per candidate.
--
-- Rule: the stage is the canonical event_type of the candidate's event
-- with the greatest (occurred_at, event_id). Ordering by occurred_at —
-- not arrival order — is what makes out-of-order webhook delivery safe.
-- event_id breaks exact ties deterministically. Events whose type has
-- no STAGE_RANK (informational types like interview.feedback_added)
-- never update this table.
CREATE TABLE IF NOT EXISTS candidate_stage (
    candidate_id        text PRIMARY KEY,
    stage               text NOT NULL,
    stage_event_id      text NOT NULL,
    stage_occurred_at   timestamptz NOT NULL,
    updated_at          timestamptz NOT NULL DEFAULT now()
);

-- Reference data loaded from the CSV snapshots by scripts/load_reference.py.
-- These are point-in-time exports, not webhook events, so they are loaded
-- directly rather than through /webhooks/events.

CREATE TABLE IF NOT EXISTS requirements (
    requirement_id  text PRIMARY KEY,
    account         text NOT NULL,
    role            text NOT NULL,
    headcount       integer NOT NULL,
    min_cgpa        numeric NOT NULL,
    raised_at       timestamptz NOT NULL,
    status          text NOT NULL,
    loaded_at       timestamptz NOT NULL DEFAULT now()
);

-- Deployments as of the 2026-10-04 snapshot. Everything that happened
-- after arrives as events and is merged in the `deployments` view.
CREATE TABLE IF NOT EXISTS deployments_snapshot (
    deployment_id   text PRIMARY KEY,
    candidate_id    text NOT NULL,
    account         text NOT NULL,
    role            text,
    start_date      date NOT NULL,
    end_date        date,
    sprint_score    integer,
    loaded_at       timestamptz NOT NULL DEFAULT now()
);

-- Message log (messages.jsonl) and matching-agent runs (agent_traces.jsonl),
-- loaded by scripts/load_reference.py. Point-in-time exports like the CSVs.
CREATE TABLE IF NOT EXISTS messages (
    message_id          text PRIMARY KEY,
    channel             text NOT NULL,
    recipient_type      text NOT NULL,
    recipient_id        text NOT NULL,
    account             text,
    requirement_id      text,
    template            text NOT NULL,
    sent_at             timestamptz NOT NULL,
    recipient_timezone  text,
    delivery_status     text NOT NULL,
    error               text,
    loaded_at           timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS messages_sent_idx ON messages (sent_at);
CREATE INDEX IF NOT EXISTS messages_recipient_idx ON messages (recipient_id);

CREATE TABLE IF NOT EXISTS agent_traces (
    run_id          text PRIMARY KEY,
    started_at      timestamptz NOT NULL,
    account         text NOT NULL,
    requirement_id  text,
    model           text,
    input           jsonb,
    tool_calls      jsonb,
    final           jsonb,
    latency_ms      integer,
    tokens          jsonb,
    loaded_at       timestamptz NOT NULL DEFAULT now()
);
