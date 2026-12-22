#!/usr/bin/env python3
"""Daily ops digest — replaces the manual morning check.

Flags three things, all computed from Postgres:

  1. Candidates stuck at one pipeline stage for > 48 working hours
     (Mon-Fri 09:00-18:00 in the stage event's account timezone).
  2. Candidates with active deployments at two accounts at once
     (overlapping [start_date, end_date] intervals).
  3. Messages sent outside the recipient's working hours
     (Mon-Fri 09:00-18:00 in recipient_timezone).

An LLM may rewrite the prose when DIGEST_LLM=1 and an API key is set,
but every name, date and number in the output must come from the facts
queried above — grounding_check() enforces that and the deterministic
template is used whenever the LLM is off or fails grounding.

Usage: python3 scripts/digest.py [--llm]
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402

UTC = timezone.utc
WORK_START = time(9, 0)
WORK_END = time(18, 0)
STUCK_WORKING_HOURS = 48
DEFAULT_TZ = "Asia/Kolkata"   # candidate base; see ASSUMPTIONS.md
ACTIVE_STAGES = ("shortlisted", "interview_scheduled", "interview_attended",
                 "offer_sent")

# ---------------------------------------------------------------------
# Working-time math
# ---------------------------------------------------------------------

def _work_intervals(day: date, tz: ZoneInfo):
    """The working-time interval [start,end) of one local date, or None."""
    if day.weekday() >= 5:
        return None
    start = datetime.combine(day, WORK_START, tzinfo=tz)
    end = datetime.combine(day, WORK_END, tzinfo=tz)
    return start, end


def working_hours_between(start: datetime, end: datetime, tz_name: str) -> float:
    """Working hours elapsed between two instants, Mon-Fri 09-18 local."""
    tz = ZoneInfo(tz_name)
    if end <= start:
        return 0.0
    total = 0.0
    day = start.astimezone(tz).date()
    last = end.astimezone(tz).date()
    while day <= last:
        iv = _work_intervals(day, tz)
        if iv:
            ws, we = iv
            lo = max(start, ws)
            hi = min(end, we)
            if hi > lo:
                total += (hi - lo).total_seconds() / 3600
        day += timedelta(days=1)
    return total


def is_working_time(ts: datetime, tz_name: str) -> bool:
    local = ts.astimezone(ZoneInfo(tz_name))
    return (local.weekday() < 5
            and WORK_START <= local.time() < WORK_END)


# ---------------------------------------------------------------------
# Facts: everything the digest is allowed to say
# ---------------------------------------------------------------------

def _account_tz() -> dict[str, str]:
    """account -> timezone from account_config/*.yaml (pyyaml is a
    fastapi dependency, always present in this project)."""
    import yaml
    tz = {}
    for path in sorted((ROOT / "account_config").glob("*.yaml")):
        cfg = yaml.safe_load(path.read_text())
        tz[cfg["account"]] = cfg["timezone"]
    return tz


def _data_now(cur) -> datetime:
    """'Now' for the digest = the latest timestamp present in the data,
    not wall-clock — the pack is a fixed historical window, and evaluating
    staleness against the real date would flag everything."""
    cur.execute("SELECT max(occurred_at) AS t FROM events")
    ev = cur.fetchone()["t"]
    cur.execute("SELECT max(sent_at) AS t FROM messages")
    msg = cur.fetchone()["t"]
    return max(t for t in (ev, msg) if t is not None)


def collect_facts(now: datetime | None = None) -> dict:
    facts = {"generated_at": None, "stuck": [], "dual_active": [],
             "odd_hours": [],
             "params": {"stuck_working_hours": STUCK_WORKING_HOURS,
                        "message_window_days": 7,
                        "work_hours": "09:00-18:00 Mon-Fri"}}
    with db.connection() as conn, conn.cursor() as cur:
        if now is None:
            now = _data_now(cur)
        facts["generated_at"] = now.isoformat()
        tzmap = _account_tz()

        # 1. Stuck candidates: stage older than 48 working hours.
        #    Only stages that expect a next move count — top-of-funnel
        #    stages (application_received, sprint_submitted) are a pool,
        #    not a stall, and deployed/offboarded are terminal.
        cur.execute("""
            SELECT cs.candidate_id, cs.stage, cs.stage_occurred_at,
                   e.account, e.requirement_id
            FROM candidate_stage cs
            LEFT JOIN events e ON e.event_id = cs.stage_event_id
            WHERE cs.stage = ANY(%s)
        """, (list(ACTIVE_STAGES),))
        for r in cur.fetchall():
            tz_name = tzmap.get(r["account"] or "", DEFAULT_TZ)
            hours = working_hours_between(r["stage_occurred_at"], now, tz_name)
            if hours > STUCK_WORKING_HOURS:
                facts["stuck"].append({
                    "candidate_id": r["candidate_id"],
                    "stage": r["stage"],
                    "since": r["stage_occurred_at"].isoformat(),
                    "working_hours": round(hours, 1),
                    "account": r["account"],
                    "requirement_id": r["requirement_id"],
                })
        facts["stuck"].sort(key=lambda x: -x["working_hours"])

        # 2. Candidates active at two accounts at once: overlapping
        #    deployment intervals at different accounts.
        cur.execute("""
            SELECT a.candidate_id, a.deployment_id AS dep_a,
                   a.account AS acct_a, a.start_date AS start_a,
                   COALESCE(a.end_date, DATE '9999-12-31') AS end_a,
                   b.deployment_id AS dep_b,
                   b.account AS acct_b, b.start_date AS start_b,
                   COALESCE(b.end_date, DATE '9999-12-31') AS end_b
            FROM deployments a
            JOIN deployments b
              ON a.candidate_id = b.candidate_id
             AND a.deployment_id < b.deployment_id
             AND a.account <> b.account
             AND a.start_date <= COALESCE(b.end_date, DATE '9999-12-31')
             AND b.start_date <= COALESCE(a.end_date, DATE '9999-12-31')
            ORDER BY a.candidate_id
        """)
        seen = set()
        for r in cur.fetchall():
            key = (r["candidate_id"], r["dep_a"], r["dep_b"])
            if key in seen:
                continue
            seen.add(key)
            overlap_start = max(r["start_a"], r["start_b"])
            overlap_end = min(r["end_a"], r["end_b"])
            facts["dual_active"].append({
                "candidate_id": r["candidate_id"],
                "dep_a": r["dep_a"], "acct_a": r["acct_a"],
                "dep_b": r["dep_b"], "acct_b": r["acct_b"],
                "overlap_start": overlap_start.isoformat(),
                "overlap_end": (None if overlap_end == date(9999, 12, 31)
                                else overlap_end.isoformat()),
            })

        # 3. Messages outside recipient working hours, in the 7 days
        #    ending at the reference 'now' (end of data).
        cur.execute("""
            SELECT message_id, recipient_id, account, template, sent_at,
                   recipient_timezone, channel
            FROM messages
            WHERE sent_at >= %s - interval '7 days'
            ORDER BY sent_at DESC
        """, (now,))
        for r in cur.fetchall():
            tz_name = r["recipient_timezone"] or DEFAULT_TZ
            try:
                ZoneInfo(tz_name)
            except Exception:
                tz_name = DEFAULT_TZ
            if not is_working_time(r["sent_at"], tz_name):
                facts["odd_hours"].append({
                    "message_id": r["message_id"],
                    "recipient_id": r["recipient_id"],
                    "account": r["account"],
                    "template": r["template"],
                    "channel": r["channel"],
                    "sent_at": r["sent_at"].isoformat(),
                    "recipient_timezone": tz_name,
                })
    return facts


# ---------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------

def render_deterministic(facts: dict) -> str:
    lines = [
        f"AntBox daily digest — generated {facts['generated_at'][:10]}",
        "",
        f"Stuck candidates (> {STUCK_WORKING_HOURS} working hours): "
        f"{len(facts['stuck'])}",
    ]
    for s in facts["stuck"][:20]:
        lines.append(
            f"  - {s['candidate_id']} at '{s['stage']}' since "
            f"{s['since'][:16].replace('T', ' ')} UTC "
            f"({s['working_hours']} working hours)"
            + (f" [{s['account']}]" if s["account"] else ""))
    if len(facts["stuck"]) > 20:
        lines.append(f"  ... and {len(facts['stuck']) - 20} more")

    lines += ["", f"Dual-active deployments (two accounts at once): "
                  f"{len(facts['dual_active'])}"]
    for d in facts["dual_active"][:20]:
        lines.append(
            f"  - {d['candidate_id']}: {d['dep_a']} ({d['acct_a']}) and "
            f"{d['dep_b']} ({d['acct_b']}), overlap "
            f"{d['overlap_start']} → {d['overlap_end'] or 'open'}")
    if len(facts["dual_active"]) > 20:
        lines.append(f"  ... and {len(facts['dual_active']) - 20} more")

    lines += ["", f"Messages outside working hours (last 7 days): "
                  f"{len(facts['odd_hours'])}"]
    for m in facts["odd_hours"][:20]:
        lines.append(
            f"  - {m['message_id']} to {m['recipient_id']} "
            f"({m['account'] or '?'}) via {m['channel']}: "
            f"{m['template']} sent {m['sent_at'][:16].replace('T', ' ')} UTC, "
            f"recipient tz {m['recipient_timezone']}")
    if len(facts["odd_hours"]) > 20:
        lines.append(f"  ... and {len(facts['odd_hours']) - 20} more")

    lines += ["", "Counts and names above come straight from Postgres."]
    return "\n".join(lines)


# ---------------------------------------------------------------------
# LLM layer (optional) + grounding
# ---------------------------------------------------------------------

_FACT_TOKEN = re.compile(
    r"\b(?:C\d{4,}|D\d{4,}|R-[A-Z]+-\d+|run_[0-9a-f]+|evt_[0-9a-f]+|msg_[0-9a-f]+)"
    r"|\b\d{4}-\d{2}-\d{2}\b|\b\d+(?:\.\d+)?\b")


def fact_corpus(facts: dict) -> str:
    """Every string the digest is allowed to mention."""
    import json
    return json.dumps(facts, default=str)


def grounding_violations(text: str, facts: dict) -> list[str]:
    """Tokens in `text` that look like facts (ids, dates, numbers) but do
    not appear anywhere in the DB-derived facts. Empty list = grounded."""
    corpus = fact_corpus(facts)
    bad = []
    for tok in _FACT_TOKEN.findall(text):
        if tok not in corpus:
            bad.append(tok)
    return sorted(set(bad))


def llm_summarize(facts: dict) -> str | None:
    """Ask an LLM for prose. Returns None unless DIGEST_LLM=1 and keys
    exist; the caller falls back to the deterministic render."""
    if os.environ.get("DIGEST_LLM") != "1":
        return None
    api_key = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return None
    # Provider call intentionally minimal; any compliant chat endpoint
    # works. The grounding check below is the real safety net.
    try:
        import urllib.request
        import json as _json
        prompt = (
            "Rewrite this ops digest as two short paragraphs of plain "
            "English. Do not add, remove or change any name, date, id or "
            "number.\n\n" + render_deterministic(facts))
        if os.environ.get("ANTHROPIC_API_KEY"):
            body = _json.dumps({
                "model": "claude-haiku-4-5-20251001",
                "max_tokens": 600,
                "messages": [{"role": "user", "content": prompt}],
            }).encode()
            req = urllib.request.Request(
                "https://api.anthropic.com/v1/messages",
                data=body,
                headers={"content-type": "application/json",
                         "x-api-key": api_key,
                         "anthropic-version": "2023-06-01"})
        else:
            body = _json.dumps({
                "model": "gpt-4o-mini",
                "messages": [{"role": "user", "content": prompt}],
            }).encode()
            req = urllib.request.Request(
                "https://api.openai.com/v1/chat/completions",
                data=body,
                headers={"content-type": "application/json",
                         "authorization": f"Bearer {api_key}"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = _json.loads(resp.read())
        if os.environ.get("ANTHROPIC_API_KEY"):
            return "".join(b.get("text", "")
                           for b in payload.get("content", []))
        return payload["choices"][0]["message"]["content"]
    except Exception as exc:  # never let the LLM break the digest
        print(f"(llm unavailable: {exc}; using deterministic render)",
              file=sys.stderr)
        return None


def build_digest(facts: dict, use_llm: bool = False) -> str:
    deterministic = render_deterministic(facts)
    if not use_llm:
        return deterministic
    candidate = llm_summarize(facts)
    if candidate is None:
        return deterministic
    violations = grounding_violations(candidate, facts)
    if violations:
        print(f"(llm output failed grounding: invented/changed "
              f"{violations}; using deterministic render)", file=sys.stderr)
        return deterministic
    return candidate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llm", action="store_true",
                        help="let an LLM rewrite the prose (needs "
                             "DIGEST_LLM=1 + API key); off by default")
    args = parser.parse_args()
    db.init_pool()
    db.apply_schema()
    with open(ROOT / "sql" / "views.sql") as fh:
        with db.connection() as conn, conn.cursor() as cur:
            cur.execute(fh.read())
            conn.commit()
    facts = collect_facts()
    print(build_digest(facts, use_llm=args.llm))
    db.close_pool()
    return 0


if __name__ == "__main__":
    sys.exit(main())
