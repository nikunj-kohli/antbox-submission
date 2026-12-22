"""Daily digest: facts come from the DB, LLM output must stay grounded."""

from datetime import datetime, timezone

import pytest

import scripts.digest as digest
from app import db
from tests.conftest import build_pack

UTC = timezone.utc


@pytest.fixture(scope="module", autouse=True)
def pack():
    build_pack()
    yield


def test_working_hours_between_simple_case():
    tz = "UTC"
    fri_17 = datetime(2026, 10, 9, 17, 0, tzinfo=UTC)   # Friday
    mon_10 = datetime(2026, 10, 12, 10, 0, tzinfo=UTC)  # Monday
    # Fri 17-18 = 1h, weekend = 0, Mon 09-10 = 1h  ->  2.0
    assert digest.working_hours_between(fri_17, mon_10, tz) == 2.0


def test_working_hours_skips_weekend_and_night():
    sat = datetime(2026, 10, 10, 12, 0, tzinfo=UTC)
    sun = datetime(2026, 10, 11, 12, 0, tzinfo=UTC)
    assert digest.working_hours_between(sat, sun, "UTC") == 0.0
    night = datetime(2026, 10, 12, 20, 0, tzinfo=UTC)
    late = datetime(2026, 10, 12, 23, 0, tzinfo=UTC)
    assert digest.working_hours_between(night, late, "UTC") == 0.0


def test_is_working_time():
    assert digest.is_working_time(
        datetime(2026, 10, 12, 10, 0, tzinfo=UTC), "UTC") is True
    assert digest.is_working_time(
        datetime(2026, 10, 10, 10, 0, tzinfo=UTC), "UTC") is False  # Sat
    assert digest.is_working_time(
        datetime(2026, 10, 12, 19, 0, tzinfo=UTC), "UTC") is False  # 19:00


def test_collect_facts_sections_and_types():
    facts = digest.collect_facts()
    assert facts["generated_at"]
    for key in ("stuck", "dual_active", "odd_hours"):
        assert isinstance(facts[key], list)
    # Every stuck entry is past the threshold and in an active stage.
    for s in facts["stuck"]:
        assert s["stage"] in digest.ACTIVE_STAGES
        assert s["working_hours"] > digest.STUCK_WORKING_HOURS
    # Every flagged message is verifiably outside working hours.
    for m in facts["odd_hours"]:
        sent = datetime.fromisoformat(m["sent_at"])
        assert not digest.is_working_time(sent, m["recipient_timezone"])


def test_dual_active_has_no_overlap_violations():
    facts = digest.collect_facts()
    for d in facts["dual_active"]:
        assert d["acct_a"] != d["acct_b"]
        assert d["overlap_start"] <= (d["overlap_end"] or "9999-12-31")


def test_render_deterministic_contains_counts():
    facts = {
        "generated_at": "2026-11-29T00:00:00+00:00",
        "stuck": [{"candidate_id": "C00001", "stage": "shortlisted",
                   "since": "2026-10-01T00:00:00+00:00",
                   "working_hours": 100.0, "account": "ALPHA",
                   "requirement_id": "R-ALPHA-001"}],
        "dual_active": [],
        "odd_hours": [{"message_id": "msg_x", "recipient_id": "C00001",
                       "account": "ALPHA", "template": "interview_reminder_v2",
                       "channel": "email",
                       "sent_at": "2026-11-29T03:00:00+00:00",
                       "recipient_timezone": "America/Los_Angeles"}],
        "params": {},
    }
    out = digest.render_deterministic(facts)
    assert "Stuck candidates" in out and "C00001" in out
    assert "Messages outside working hours" in out and "msg_x" in out
    assert "Dual-active deployments" in out


def test_grounding_catches_invented_facts():
    facts = {
        "generated_at": "2026-11-29T00:00:00+00:00",
        "stuck": [{"candidate_id": "C00001", "stage": "shortlisted",
                   "since": "2026-10-01T00:00:00+00:00",
                   "working_hours": 100.0, "account": "ALPHA",
                   "requirement_id": "R-ALPHA-001"}],
        "dual_active": [], "odd_hours": [], "params": {},
    }
    good = "C00001 has been shortlisted since 2026-10-01."
    assert digest.grounding_violations(good, facts) == []
    bad = "C99999 was deployed on 2026-12-01 and owes 42 hours."
    violations = digest.grounding_violations(bad, facts)
    assert "C99999" in violations
    assert "2026-12-01" in violations


def test_build_digest_falls_back_when_llm_hallucinates(monkeypatch):
    facts = {
        "generated_at": "2026-11-29T00:00:00+00:00",
        "stuck": [{"candidate_id": "C00001", "stage": "shortlisted",
                   "since": "2026-10-01T00:00:00+00:00",
                   "working_hours": 100.0, "account": "ALPHA",
                   "requirement_id": "R-ALPHA-001"}],
        "dual_active": [], "odd_hours": [], "params": {},
    }
    monkeypatch.setattr(digest, "llm_summarize",
                        lambda f: "Everything is fine; C77777 is happy.")
    out = digest.build_digest(facts, use_llm=True)
    # Hallucinated id must not survive — deterministic render wins.
    assert "C77777" not in out
    assert "come straight from Postgres" in out


def test_build_digest_uses_grounded_llm_output(monkeypatch):
    facts = {
        "generated_at": "2026-11-29T00:00:00+00:00",
        "stuck": [{"candidate_id": "C00001", "stage": "shortlisted",
                   "since": "2026-10-01T00:00:00+00:00",
                   "working_hours": 100.0, "account": "ALPHA",
                   "requirement_id": "R-ALPHA-001"}],
        "dual_active": [], "odd_hours": [], "params": {},
    }
    monkeypatch.setattr(digest, "llm_summarize",
                        lambda f: "One candidate, C00001, is stuck "
                                  "since 2026-10-01.")
    out = digest.build_digest(facts, use_llm=True)
    assert "C00001" in out and "2026-10-01" in out
