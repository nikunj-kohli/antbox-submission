# Proofs and week-over-week explanations

Hand-checkable counts behind each promised number, plus one line for every
week-over-week move larger than 5 points. All lists are produced by the
detail views in `sql/views.sql` — run `make metrics` then query
`alpha_requirement_detail`, `beta_deployment_detail`,
`gamma_interview_detail` to reproduce.

## ALPHA — proof, week of 2026-11-02 (met 1/6 = 16.7%)

Valid interviews (scheduled ≤ deadline, slot 09:00–17:00 PT Mon–Fri,
no active deployment elsewhere), from `alpha_requirement_detail` ⋈
`requirements`:

| Requirement | Valid candidates | Count | Met? |
|---|---|---|---|
| R-ALPHA-025 | C00662 | 1 | no |
| R-ALPHA-026 | C02421 | 1 | no |
| R-ALPHA-027 | C01420 | 1 | no |
| R-ALPHA-028 | C01228, C01314 | 2 | no |
| R-ALPHA-029 | C02124 | 1 | no |
| R-ALPHA-030 | C00118, C00161, C01395, C02593 | 4 | **yes** |

Only R-ALPHA-030 reaches 3 → 1/6, matching `alpha_weekly`.

### ALPHA week-over-week moves > 5 points

- **Oct 19 → Oct 26 (83.3 → 66.7):** the ops-bot timezone flip lands
  Oct 26; requirements raised Oct 28+ start getting IST-hour slots that
  don't count. First bad-slot interviews appear in `alpha_requirement_detail`.
- **Oct 26 → Nov 2 (66.7 → 16.7):** bad slots dominate — only 11/25, 15/32
  and 15/31 scheduled interviews land in LA hours that week; just
  R-ALPHA-030 reaches 3 valid. 2 requirements also had candidates blocked
  by active deployments elsewhere.
- **Nov 2 → Nov 9 (16.7 → 50.0):** partial recovery as some slots land in
  hours; still 3 requirements touched by dep-blocked interviews.
- **Nov 9 → Nov 16 (50.0 → 16.7):** worst week — 4 requirements had
  dep-blocked interviews and only 3 had enough slot-fixable candidates;
  R-ALPHA-038 and R-ALPHA-040 finished with 0 valid interviews.

## BETA — proof, week of 2026-10-19 (retained 5/9 = 55.6%)

Every deployment whose day 90 (`start_date + 90`) falls in this week,
from `beta_deployment_detail`:

| Deployment | Candidate | Start | Day 90 | End | Retained? |
|---|---|---|---|---|---|
| D0014 | C90014 | 2026-07-21 | 2026-10-19 | 2026-08-10 | no |
| D0020 | C90020 | 2026-07-22 | 2026-10-20 | 2026-09-04 | no |
| D0025 | C90025 | 2026-07-27 | 2026-10-25 | 2026-09-19 | no |
| D0028 | C90028 | 2026-07-27 | 2026-10-25 | 2026-09-11 | no |
| D0016 | C90016 | 2026-07-21 | 2026-10-19 | — | yes |
| D0017 | C90017 | 2026-07-23 | 2026-10-21 | — | yes |
| D0018 | C90018 | 2026-07-22 | 2026-10-20 | — | yes |
| D0019 | C90019 | 2026-07-22 | 2026-10-20 | — | yes |
| D0022 | C90022 | 2026-07-27 | 2026-10-25 | — | yes |

4 ended on or before day 90 → 5/9 retained, matching `beta_weekly`.

### BETA week-over-week moves > 5 points

- **Oct 12 → Oct 19 (83.3 → 55.6):** four sub-65-score July deployments
  (scores 44–60) hit day 90 already ended — the min_sprint_score=40
  cohort attriting, see DIAGNOSIS cause 3.
- **Oct 19 → Oct 26 (55.6 → 85.7):** smaller denominator (7 vs 9) and
  fewer leavers reaching day 90 that week.
- **Nov 9 → Nov 16 (100 → 83.3):** D0037 and D0047 (scores 57, 45) reach
  day 90; both ended ~day 63 (offboard events, "performance" /
  "left for full-time role").
- **Nov 16 → Nov 23 (83.3 → 100):** the remaining day-90 cohort all
  retained.

## GAMMA — proof, week of 2026-11-23 (no-shows 7/21 = 33.3%)

Every interview (latest schedule per candidate+requirement) whose slot
started this IST week, from `gamma_interview_detail`:

Attended (14): C00020, C00181, C00208, C00627, C00897, C01024, C01047,
C01312, C01601, C01854, C01988(R-GAMMA-033), C02250, C02546, C02559.

No-show (7): C00305, C00703, C00734, C01083, C01426, C01988(R-GAMMA-032),
C02591.

7/21 = 33.3%, matching `gamma_weekly`. (C01988 appears twice — two
requirements, one attended, one no-show; interviews are counted per
candidate+requirement per contracts.md.)

### GAMMA week-over-week moves > 5 points

- **Oct 5 → Oct 12 (10.0 → 15.4):** one extra no-show (2/13); normal
  variance, pre-outage.
- **Oct 19 → Oct 26 (10.0 → 17.4):** `interview_reminder_v3` failures
  begin Oct 20 (`template_not_approved`); first full week of the outage.
- **Nov 2 → Nov 9 (15.4 → 23.8) and Nov 16 → Nov 23 (14.3 → 33.3):**
  reminder outage continues — interviews whose v3 reminder failed no-show
  at 24.3% vs 11.1% when a reminder was delivered (DIAGNOSIS cause 4).
