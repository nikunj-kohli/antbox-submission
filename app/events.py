"""Normalize pipeline webhook payloads into one canonical shape.

The pack contains two wire schemas:

- v1: {"event_id", "type", "candidate_id", "account", "requirement_id",
       "ts" (ISO-8601), "payload"}
- v2: {"schema_version": 2, "id", "event_type" (dotted), "occurred_at"
       (epoch milliseconds), "data": {"candidate": {"id"}, "account_code",
       "req_id", ...}}}

Anything that cannot be turned into a canonical event raises EventError
with a short machine-readable reason; the endpoint dead-letters it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone

# Canonical pipeline order. Used to decide whether an event can move a
# candidate's stage; events missing from this map are stored but never
# change the stage (e.g. interview.feedback_added is informational).
STAGE_RANK = {
    "application_received": 1,
    "sprint_submitted": 2,
    "shortlisted": 3,
    "interview_scheduled": 4,
    "interview_attended": 5,
    "offer_sent": 6,
    "deployed": 7,
    "offboarded": 8,
}

# v2 dotted event types -> canonical v1-style names.
V2_TYPE_MAP = {
    "application.received": "application_received",
    "sprint.submitted": "sprint_submitted",
    "candidate.shortlisted": "shortlisted",
    "interview.scheduled": "interview_scheduled",
    "interview.completed": "interview_attended",
    "interview.feedback_added": "interview.feedback_added",
    "offer.sent": "offer_sent",
    "placement.confirmed": "deployed",
    "placement.ended": "offboarded",
}

EPOCH_MS_THRESHOLD = 100_000_000_000  # ~1973 in ms, ~5138 in s


class EventError(Exception):
    """Raised when a payload cannot be normalized. `reason` is stored
    verbatim in dead_letters.reason."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class NormalizedEvent:
    event_id: str
    schema_version: int
    event_type: str          # canonical name (v2 dotted types mapped)
    raw_type: str            # type string exactly as sent
    candidate_id: str
    account: str | None      # upper-cased partner code, None if absent
    requirement_id: str | None
    occurred_at: datetime    # timezone-aware, UTC
    data: dict               # v1 payload / v2 data object
    raw: dict                # the whole original event


def normalize(raw_body: bytes) -> NormalizedEvent:
    """Parse and validate one webhook body. Raises EventError on anything
    malformed; the caller dead-letters instead of storing."""
    try:
        body = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise EventError("invalid_json") from exc
    if not isinstance(body, dict):
        raise EventError("not_an_object")

    if "event_type" in body:
        return _normalize_v2(body)
    if "type" in body:
        return _normalize_v1(body)
    raise EventError("unrecognized_schema")


def _normalize_v1(body: dict) -> NormalizedEvent:
    event_id = _require_str(body, "event_id")
    raw_type = _require_str(body, "type")
    candidate_id = _require_str(body, "candidate_id")
    occurred_at = _parse_ts(body.get("ts"), "ts")

    return NormalizedEvent(
        event_id=event_id,
        schema_version=1,
        event_type=raw_type,
        raw_type=raw_type,
        candidate_id=candidate_id,
        account=_clean_account(body.get("account")),
        requirement_id=_opt_str(body.get("requirement_id")),
        occurred_at=occurred_at,
        data=body.get("payload") if isinstance(body.get("payload"), dict) else {},
        raw=body,
    )


def _normalize_v2(body: dict) -> NormalizedEvent:
    event_id = _require_str(body, "id")
    raw_type = _require_str(body, "event_type")
    occurred_at = _parse_ts(body.get("occurred_at"), "occurred_at")

    data = body.get("data")
    if not isinstance(data, dict):
        raise EventError("missing_data")
    candidate = data.get("candidate")
    candidate_id = candidate.get("id") if isinstance(candidate, dict) else None
    if not isinstance(candidate_id, str) or not candidate_id:
        raise EventError("missing_candidate_id")

    return NormalizedEvent(
        event_id=event_id,
        schema_version=int(body.get("schema_version") or 2),
        event_type=V2_TYPE_MAP.get(raw_type, raw_type),
        raw_type=raw_type,
        candidate_id=candidate_id,
        account=_clean_account(data.get("account_code")),
        requirement_id=_opt_str(data.get("req_id")),
        occurred_at=occurred_at,
        data=data,
        raw=body,
    )


def _require_str(body: dict, key: str) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value:
        raise EventError(f"missing_{key}")
    return value


def _opt_str(value) -> str | None:
    return value if isinstance(value, str) and value else None


def _clean_account(value) -> str | None:
    """Partner codes arrive in mixed case across schemas ('gamma' vs
    'GAMMA'); normalize to upper case. Typos in the source data are kept
    as sent — cleaning them is a data problem, not an ingestion one."""
    if not isinstance(value, str) or not value:
        return None
    return value.strip().upper() or None


def _parse_ts(value, field: str) -> datetime:
    if value is None:
        raise EventError(f"missing_{field}")
    if isinstance(value, bool):
        raise EventError(f"invalid_{field}")
    if isinstance(value, (int, float)):
        # Epoch timestamp. v2 sends milliseconds; accept seconds too.
        seconds = value / 1000 if abs(value) > EPOCH_MS_THRESHOLD else value
        try:
            return datetime.fromtimestamp(seconds, tz=timezone.utc)
        except (OverflowError, OSError, ValueError) as exc:
            raise EventError(f"invalid_{field}") from exc
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise EventError(f"invalid_{field}")
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError as exc:
            raise EventError(f"invalid_{field}") from exc
        if parsed.tzinfo is None:
            # No offset in the payload; assume UTC rather than dropping
            # the event, and record the assumption in ASSUMPTIONS.md.
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    raise EventError(f"invalid_{field}")
