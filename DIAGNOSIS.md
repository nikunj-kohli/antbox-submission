# Diagnosis

Every figure below is reproducible: `make metrics` (loads the pack and
prints `alpha_weekly`, `beta_weekly`, `gamma_weekly` from `sql/views.sql`),
or the queries cited inline against the same Postgres.

## The numbers, as counted

| Week (Mon) | ALPHA met/raised | BETA retained d90 | GAMMA no-show % |
|---|---|---|---|
| 2026-10-05 | 5/6 = 83.3% | 6/6 = 100% | 10.0% |
| 2026-10-12 | 5/6 = 83.3% | 5/6 = 83.3% | 15.4% |
| 2026-10-19 | 5/6 = 83.3% | 5/9 = 55.6% | 10.0% |
| 2026-10-26 | 4/6 = 66.7% | 6/7 = 85.7% | 17.4% |
| 2026-11-02 | 1/6 = 16.7% | 7/8 = 87.5% | 15.4% |
| 2026-11-09 | 3/6 = 50.0% | 3/3 = 100% | 23.8% |
| 2026-11-16 | 1/6 = 16.7% | 5/6 = 83.3% | 14.3% |
| 2026-11-23 | 0/0 (6 pending) | 5/5 = 100% | 33.3% |

All three promises are breached in the back half of the window. Four
distinct causes; two are configuration (fixed in `account_config/`), two
are engineering (bug reports below).

---

## Cause 1 — ALPHA timezone was switched to IST by an ops script [CONFIG, FIXED]

`account_config/alpha.yaml` `config_history` shows `timezone` changed
`America/Los_Angeles → Asia/Kolkata` on 2026-10-26 by `ops-bot` ("bulk
template sync"). The contract counts in Los Angeles time; the scheduler
and notifier kept using the config value.

**Evidence**

- In-hours interview slots (09:00–17:00 PT, Mon–Fri) ran ~100% through the
  week of Oct 19, then fell to ~50%: 23/24, 27/27, 31/31 in-hours before
  Oct 26 vs 21/31, 11/25, 15/32, 15/31 after (`events` ⋈ `requirements`,
  `slot_start` converted to `America/Los_Angeles`).
- Slots cluster at 00:30/01:30/02:30/20:30/22:30 PT — exactly IST business
  hours (PT+12:30). Example: `evt` rows for R-ALPHA-025+ show
  `slot_start` values like `2026-11-02T20:30:00-08:00`.
- 8 interview slots land on Sat/Sun PT after the change (0 before).
- Partner notices: 94 of 145 `partner_interview_notice` emails to
  `alpha-hiring` sent since Oct 26 arrive outside 09:00–17:00 PT or on a
  weekend (they go out at "09:00" config-local = ~19:30–20:50 PT the
  previous evening). This is the "middle of the night" complaint in
  `alpha_email.eml`.
- ALPHA weekly met% drops the same week: 83.3 → 66.7 → 16.7.

**Fix applied:** `timezone` reverted to `America/Los_Angeles` in
`account_config/alpha.yaml` (+ config_history entry).

**Impact (counterfactual, same events, slot-hours rule relaxed):**
requirements that would have reached 3 valid interviews had slots been
booked in LA hours — week of Oct 26: +2 (→6/6), Nov 2: +4 (→5/6),
Nov 9: +2 (→5/6), Nov 16: +3 (→4/6). Query: the `per` CTE in the ALPHA
section of the diagnosis queries (`bad_slot_only` column), run against
`alpha_requirement_detail`.

## Cause 2 — Matcher interviews candidates who are already deployed elsewhere [ENGINEERING]

ALPHA's email names this one. The matching agent is called with
`exclude_stages: ["deployed"]` (see `agent_traces.jsonl` `tool_calls`),
but "deployed" is a *stage*, and `candidate_stage` only holds the latest
pipeline event. A candidate who deployed at BETA/GAMMA and then re-enters
the funnel (new `application_received`/`sprint_submitted`/`shortlisted`
events — common in this data, e.g. C00828 deployed Oct 25, shortlisted
again Nov 6) has a current stage like `shortlisted` or
`interview_scheduled`, so the exclusion never fires. The active
deployment lives in `deployments`, which `search_candidates` never
checks.

**Evidence**

- `alpha_requirement_detail WHERE deployed_elsewhere`: **22 interview
  slots across 15 candidates for 14 ALPHA requirements** were scheduled
  for people holding an active deployment at another partner at schedule
  time. First hit Nov 4 (`C02320`, R-ALPHA-025), continuing through
  Nov 28.
- Trace proof the filter was applied and still missed them: e.g.
  `run_cfa9d1842730` (ALPHA, R-ALPHA-037, 2026-11-17) — `search_candidates`
  called with `exclude_stages:["deployed"]` returned `C00828` at stage
  `bootcamp_complete` while C00828's BETA deployment was active.
- These interviews cannot count toward the promise (contract excludes
  them), so they are pure waste: engineer time, partner goodwill, and
  they crowd out slots that could have gone to eligible candidates.

**Bug report (reproducible in ~10 min):**

> `search_candidates` excludes by pipeline *stage* only. Candidates with
> an active placement elsewhere keep moving through the funnel for new
> requirements, so their stage is no longer `deployed` and they pass the
> filter. Steps: deploy a candidate at partner X (stage → `deployed`),
> then send them a fresh `application_received` + `sprint_submitted` +
> `shortlisted` for partner Y; run matching for Y — the candidate is
> returned despite `exclude_stages:["deployed"]` and an open deployment.
> Expected: candidates with `end_date IS NULL` (or `end_date` in future)
> in `deployments` are excluded regardless of stage. Actual: only the
> stage label is checked.

**Not fixable in YAML:** `eligibility.exclude_stages` cannot express
"has an active deployment". Needs the tool to join the deployments table.
Until then, ALPHA misses will persist even with correct timezones —
3–4 requirements in the Nov 2/9/16 weeks each had dep-blocked interviews
and stayed under 3 valid.

## Cause 3 — BETA lowered its sprint-score floor and started hiring interns who leave early [CONFIG, FIXED]

`account_config/beta.yaml` `config_history`: `eligibility.min_sprint_score`
changed 65 → 40 on 2026-07-20 ("fill BETA backlog faster"). Every BETA
deployment with `sprint_score < 65` starts on or after Jul 21 — the change
is visible in the data.

**Evidence**

- Of the 8 BETA deployments that failed day-90 retention in the window,
  sprint scores are 69, 44, 60, 55, 52, 53, 57, 45 — seven of eight below
  65; the cohort averages 55.5 vs 76.8 for retained interns
  (`beta_deployment_detail`).
- They didn't barely miss: end dates are 20–63 days after start
  (e.g. D0014: Jul 21 → Aug 10; D0037 offboarded Oct 12 for "performance";
  D0047 Oct 22 "left for full-time role" — offboard events
  `evt_6e9a7fe40ebdc62aa4b1`-era rows in `events`).
- BETA weekly retention breaches 90% in four of eight weeks (55.6% worst).

**Fix applied:** `min_sprint_score` restored to 65.

**Impact (counterfactual — deployments with score < 65 removed, as they
would never have been made):** every week goes to 100% except Oct 12
(83.3%, one score-69 leaver remains) — vs actual 55.6–87.5%.

## Cause 4 — GAMMA switched to a WhatsApp template Meta never approved [CONFIG, FIXED]

`account_config/gamma.yaml`: `messages.reminder_template` changed
`interview_reminder_v2 → interview_reminder_v3` on 2026-10-19. The file's
own comment says only v1/v2 are Meta-approved.

**Evidence**

- `messages` table: **111 `interview_reminder_v3` sends, all
  `delivery_status='failed'`, `error='template_not_approved'`**, first
  failure 2026-10-20, continuing to Nov 29. Zero v3 successes.
- No-show rate by reminder outcome (interviews with slot week ≥ Oct 19):
  failed v3 reminder → **24.3%** no-show (27/111); delivered v2 → 11.1%
  (1/9). GAMMA weekly no-show% climbs 10.0 → 33.3% over the window.
- Pre-change baseline was ~10% — right at the promise boundary, so the
  reminder outage is what pushes it over.

**Fix applied:** `reminder_template` reverted to `interview_reminder_v2`.
Marketing should resubmit v3 copy through Meta approval before reuse.

## Cause 5 — Upstream emits malformed webhook payloads [ENGINEERING, minor]

31 events dead-lettered on replay: 6 truncated JSON lines, 10 unparseable
timestamps (`"yesterday"`, `"32/10/2026 10:00"`, month `2026-13-01`), 15
events with `candidate_id: null`. Two of the dead-lettered events are
`interview_scheduled` (ALPHA R-ALPHA-007 `evt_cb7427c6e9c6e446cc0b`,
GAMMA R-GAMMA-017 `evt_1c1da98435a1c6d787c0`) — real interviews that
vanished from the pipeline.

**Bug report:** upstream form/scheduler payloads reach the webhook
truncated or with placeholder timestamps; 0.5% of traffic. The ingestion
service handles them correctly (dead-letter + reason, idempotent), but the
source emitters need validation. Repro: `python3 scripts/replay.py`
then `SELECT * FROM dead_letters`.

## Secondary observation — BETA scheduler ignores `interview_hours.days`

BETA config allows Mon–Thu 10:00–16:00 Europe/Berlin, but 15 interview
slots were booked on Fridays (mostly 16:00) — e.g. R-BETA-014/015/016 in
late Nov. Doesn't touch BETA's day-90 number, but it's the same class of
config-drift bug as Cause 1: the scheduler is not enforcing
`interview_hours.days`. Worth an engineering look alongside Cause 2.

## What I did NOT find

- No missing interviews due to our ingestion: replay is idempotent and
  stage computation is order-independent (tested).
- ALPHA's early-window misses (Oct 5–19, one requirement/week at 2 valid
  interviews) are coverage, not a defect — the agent simply scheduled
  fewer than 3 in-window interviews for those reqs before the timezone
  change; no single bug explains them.
