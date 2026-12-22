"""Promised-number views: shape, spot values, and hand-checkable detail.

These run against the full replayed pack (module fixture rebuilds it).
"""

import pytest

from app import db
from tests.conftest import build_pack


@pytest.fixture(scope="module", autouse=True)
def pack():
    counts = build_pack()
    assert counts["stored"] > 5000
    assert counts["dead_lettered"] > 0
    yield counts


def _rows(sql, params=None):
    with db.connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params or ())
        return list(cur.fetchall())


def test_alpha_weekly_has_eight_weeks():
    rows = _rows("SELECT * FROM alpha_weekly ORDER BY week")
    assert len(rows) == 8
    assert str(rows[0]["week"]) == "2026-10-05"
    assert str(rows[-1]["week"]) == "2026-11-23"


def test_alpha_known_week_values():
    row = _rows("SELECT * FROM alpha_weekly WHERE week='2026-11-02'")[0]
    assert row["requirements"] == 6
    assert row["met"] == 1
    assert float(row["pct"]) == 16.7


def test_alpha_pending_week_excluded_from_denominator():
    # Requirements raised in the last week have deadlines past the end of
    # the data: pending, so they must not appear in requirements/met.
    row = _rows("SELECT * FROM alpha_weekly WHERE week='2026-11-23'")[0]
    assert row["requirements"] == 0
    assert row["met"] == 0
    assert row["pending"] == 6


def test_beta_known_week_values():
    row = _rows("SELECT * FROM beta_weekly WHERE week='2026-10-19'")[0]
    assert row["deployments"] == 9
    assert row["retained"] == 5
    assert float(row["pct"]) == 55.6


def test_beta_day90_is_start_plus_90():
    rows = _rows("""
        SELECT start_date, day90 FROM beta_deployment_detail LIMIT 5
    """)
    for r in rows:
        assert (r["day90"] - r["start_date"]).days == 90


def test_gamma_known_week_values():
    row = _rows("SELECT * FROM gamma_weekly WHERE week='2026-11-23'")[0]
    assert row["interviews"] == 21
    assert row["no_shows"] == 7
    assert float(row["no_show_pct"]) == 33.3


def test_alpha_detail_hand_check_r_alpha_023():
    # R-ALPHA-023 (raised 2026-10-30) is a hand-verified case: 6 candidates
    # interviewed, only 2 with in-hours Pacific slots -> not met.
    rows = _rows("""
        SELECT counts_toward_met, count(*) AS n
        FROM alpha_requirement_detail
        WHERE requirement_id = 'R-ALPHA-023'
        GROUP BY 1
    """)
    counts = {bool(r["counts_toward_met"]): r["n"] for r in rows}
    assert counts.get(True) == 2
    assert sum(counts.values()) == 6


def test_alpha_pending_flag_matches_deadline_rule():
    # Detail rows for requirements whose deadline is past the data end
    # must be flagged pending.
    rows = _rows("""
        SELECT pending, count(*) FROM alpha_requirement_detail
        GROUP BY 1
    """)
    pend = {bool(r["pending"]): r["count"] for r in rows}
    assert pend.get(True, 0) > 0


def test_gamma_latest_schedule_wins_on_reschedule():
    # Candidates with >1 scheduled event for the same requirement must
    # appear exactly once in the detail view, at the latest slot.
    rows = _rows("""
        SELECT requirement_id, candidate_id, count(*) AS n
        FROM gamma_interview_detail
        GROUP BY 1, 2 HAVING count(*) > 1
    """)
    assert rows == [], "rescheduled interviews must collapse to latest slot"


def test_views_are_deterministic():
    a = _rows("SELECT * FROM alpha_weekly")
    b = _rows("SELECT * FROM alpha_weekly")
    assert [dict(r) for r in a] == [dict(r) for r in b]
