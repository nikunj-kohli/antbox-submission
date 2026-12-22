# Assumptions

Ingestion decisions made where the brief or data was ambiguous. One line
of reasoning each; revisit if the review call disagrees.

- **Current stage = latest event by `occurred_at`.** A candidate's stage is
  the canonical type of their event with the greatest `(occurred_at,
  event_id)`, not the highest rank ever reached and not arrival order.
  Reason: the real data shows candidates re-entering the pipeline after
  `deployed` (e.g. C00828 deployed 2026-10-25, shortlisted again
  2026-11-06), so "furthest stage ever" would misreport where they are now.
- **`event_id` breaks `occurred_at` ties.** Deterministic and independent
  of delivery order; the data contains same-timestamp event pairs.
- **Events with no pipeline rank are stored but never set a stage.**
  `interview.feedback_added` (schema v2) is informational, not a stage.
- **Missing `candidate_id` is dead-lettered, not stored.** 15 v1 events
  arrive with `candidate_id: null` and no candidate anywhere in the
  payload; there is no way to attach them to a pipeline, so they go to
  `dead_letters` with reason `missing_candidate_id` rather than being
  silently kept or dropped.
- **Unparseable timestamps are dead-lettered** (`invalid_ts`). 10 events
  carry `ts` values like `"yesterday"`, `"32/10/2026 10:00"` or month 13.
  Storing them with a null timestamp would corrupt stage ordering.
- **Naive ISO timestamps (no offset) are assumed UTC.** None exist in the
  pack today; choosing UTC over local-guessing keeps ordering sane.
- **Numeric timestamps are epoch time**, milliseconds when the magnitude
  says so (>1e11), seconds otherwise.
- **Account codes are upper-cased, not corrected.** The pack contains
  `gama`, `ALPA`, `DELTA`; we normalize case only. Whether these are real
  partner accounts or typos is a diagnosis question (see DIAGNOSIS.md),
  not an ingestion one.
- **Dead letters dedupe on a SHA-256 of the raw body**, so replaying the
  pack cannot pile up duplicate dead-letter rows.
- **HTTP 400 for dead-lettered events.** "Rejected" in the brief reads as
  a client-visible rejection; the row is still persisted with a reason.

## Metrics (Part B)

- **ALPHA interview slot window is [09:00, 17:00) PT.** "Between 09:00
  and 17:00" — a 17:00 start leaves no interview time inside the window.
- **"Active deployment" for ALPHA = `start_date <= schedule_date` and
  (`end_date` null or `end_date > schedule_date`)** at another partner,
  with the schedule date taken in Los Angeles time. An end_date equal to
  the schedule date counts as ended (not active).
- **5 business days** = five Mon–Fri days strictly after the raise date,
  same local clock time in the account zone (raise day never counts).
- **Pending** = deadline instant later than the max `occurred_at` in
  `events` (end of data).
- **BETA weeks** run Mon–Sun on the `day90` calendar date; the contract
  names no timezone for BETA, so pure date math is used (no zone needed).
- **GAMMA interviews are counted per (candidate, requirement) pair** —
  the latest `interview_scheduled` only; a pair with an
  `interview_attended` event for the same pair is not a no-show, even if
  the attendance belonged to an earlier slot (literal contract reading).
- **Scheduled events without a parseable `slot_start`** are stored but
  cannot count toward any weekly number (no slot to place in a week).

## Digest (Part E)

- **"Stuck" covers only stages that expect a next move**
  (shortlisted, interview_scheduled, interview_attended, offer_sent).
  Top-of-funnel stages are a pool, not a stall; deployed/offboarded are
  terminal. Without this the digest flags ~2,000 rows of noise.
- **48 working hours** = 48h of Mon–Fri 09:00–18:00 local time, measured
  in the stage event's account timezone (candidate base
  Asia/Kolkata when the event has no account).
- **"Two accounts at once"** = overlapping `[start_date, end_date]`
  deployment intervals at different accounts; open end dates count as
  still active.
- **Messages outside working hours** = sent_at outside Mon–Fri
  09:00–18:00 in `recipient_timezone`; evaluated over the 7 days ending
  at the latest timestamp in the data (the pack is a fixed window).
- **LLM grounding** = every id/date/number-shaped token in LLM prose must
  appear verbatim in the DB-derived facts; violations fall back to the
  deterministic render.
