-- Promised-number views. One per account, counted exactly as
-- contracts.md specifies. Run scripts/metrics.py to apply and print.
--
-- Week convention everywhere: Monday 2026-10-05 .. Sunday 2026-11-29,
-- measured in the account's contract time zone.

-- ---------------------------------------------------------------------
-- deployments: CSV snapshot (to 2026-10-04) overlaid with post-snapshot
-- webhook events. deployed/placement.confirmed add rows; offboarded /
-- placement.ended set end_date (payload end_date, else event date).
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW deployments AS
WITH snap AS (
    SELECT deployment_id, candidate_id, account, role,
           start_date, end_date, sprint_score, 'snapshot' AS source
    FROM deployments_snapshot
),
starts AS (
    SELECT DISTINCT ON (e.data->>'deployment_id')
           e.data->>'deployment_id'                    AS deployment_id,
           e.candidate_id,
           e.account,
           NULL::text                                  AS role,
           NULLIF(e.data->>'start_date', '')::date      AS start_date,
           NULL::date                                   AS end_date,
           NULL::integer                                AS sprint_score,
           'event'                                      AS source
    FROM events e
    WHERE e.event_type = 'deployed'
      AND e.data->>'deployment_id' IS NOT NULL
    ORDER BY e.data->>'deployment_id', e.occurred_at, e.event_id
),
ends AS (
    SELECT DISTINCT ON (e.data->>'deployment_id')
           e.data->>'deployment_id' AS deployment_id,
           COALESCE(NULLIF(e.data->>'end_date', '')::date,
                    e.occurred_at::date) AS end_date
    FROM events e
    WHERE e.event_type = 'offboarded'
      AND e.data->>'deployment_id' IS NOT NULL
    ORDER BY e.data->>'deployment_id', e.occurred_at DESC, e.event_id DESC
),
all_deps AS (
    SELECT * FROM snap
    UNION ALL
    SELECT s.* FROM starts s
    WHERE NOT EXISTS (
        SELECT 1 FROM snap WHERE snap.deployment_id = s.deployment_id
    )
)
SELECT d.deployment_id, d.candidate_id, d.account, d.role,
       d.start_date,
       COALESCE(en.end_date, d.end_date) AS end_date,
       d.sprint_score, d.source
FROM all_deps d
LEFT JOIN ends en ON en.deployment_id = d.deployment_id;

-- ---------------------------------------------------------------------
-- add_business_days: instant `start_ts` plus `n` Mon-Fri days, keeping
-- the same local clock time in `tz`. The start day itself never counts.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION add_business_days(start_ts timestamptz,
                                             n integer, tz text)
RETURNS timestamptz
LANGUAGE plpgsql STABLE AS $$
DECLARE
    local_ts   timestamp;
    d          date;
    counted    integer := 0;
BEGIN
    local_ts := start_ts AT TIME ZONE tz;
    d := local_ts::date;
    WHILE counted < n LOOP
        d := d + 1;
        IF extract(isodow FROM d) < 6 THEN
            counted := counted + 1;
        END IF;
    END LOOP;
    RETURN (d + local_ts::time) AT TIME ZONE tz;
END;
$$;

-- ---------------------------------------------------------------------
-- ALPHA: "every open requirement gets at least 3 interview-ready
-- candidates within 5 business days" (America/Los_Angeles).
--
-- A requirement is met when >= 3 distinct candidates each have an
-- interview that:
--   * was scheduled (latest schedule event only) no later than the
--     requirement's 5-business-day deadline,
--   * has a slot starting 09:00-17:00 Mon-Fri in Los Angeles time
--     ([09:00, 17:00) — a 17:00 start leaves no interview time),
--   * the candidate was not in an active deployment at another partner
--     on the LA date the interview was scheduled
--     (active = start_date <= day AND (no end_date OR end_date > day)).
-- Denominator = requirements raised that week, minus pending ones whose
-- deadline falls after the last event in the data.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW alpha_weekly AS
WITH req AS (
    SELECT requirement_id, raised_at,
           add_business_days(raised_at, 5, 'America/Los_Angeles') AS deadline
    FROM requirements
    WHERE account = 'ALPHA'
),
data_end AS (
    SELECT max(occurred_at) AS ts FROM events
),
latest_sched AS (
    SELECT DISTINCT ON (e.requirement_id, e.candidate_id)
           e.requirement_id,
           e.candidate_id,
           e.occurred_at AS scheduled_at,
           NULLIF(e.data->>'slot_start', '')::timestamptz AS slot_start
    FROM events e
    JOIN req r ON r.requirement_id = e.requirement_id
    WHERE e.event_type = 'interview_scheduled'
    ORDER BY e.requirement_id, e.candidate_id,
             e.occurred_at DESC, e.event_id DESC
),
scored AS (
    SELECT s.requirement_id,
           s.candidate_id,
           s.scheduled_at <= r.deadline AS within_deadline,
           s.slot_start AT TIME ZONE 'America/Los_Angeles' AS slot_local,
           EXISTS (
               SELECT 1 FROM deployments d
               WHERE d.candidate_id = s.candidate_id
                 AND d.account <> 'ALPHA'
                 AND d.start_date
                     <= (s.scheduled_at AT TIME ZONE 'America/Los_Angeles')::date
                 AND COALESCE(d.end_date, 'infinity'::date)
                     >  (s.scheduled_at AT TIME ZONE 'America/Los_Angeles')::date
           ) AS deployed_elsewhere
    FROM latest_sched s
    JOIN req r ON r.requirement_id = s.requirement_id
),
valid_interviews AS (
    SELECT requirement_id, candidate_id
    FROM scored
    WHERE within_deadline
      AND slot_local IS NOT NULL
      AND extract(isodow FROM slot_local) BETWEEN 1 AND 5
      AND slot_local::time >= time '09:00'
      AND slot_local::time <  time '17:00'
      AND NOT deployed_elsewhere
),
met AS (
    SELECT requirement_id
    FROM valid_interviews
    GROUP BY requirement_id
    HAVING count(DISTINCT candidate_id) >= 3
),
per_req AS (
    SELECT r.requirement_id,
           date_trunc('week', r.raised_at
                      AT TIME ZONE 'America/Los_Angeles')::date AS week,
           (r.deadline > (SELECT ts FROM data_end)) AS pending,
           (m.requirement_id IS NOT NULL) AS met
    FROM req r
    LEFT JOIN met m ON m.requirement_id = r.requirement_id
)
SELECT week,
       count(*) FILTER (WHERE NOT pending)                    AS requirements,
       count(*) FILTER (WHERE NOT pending AND met)            AS met,
       round(100.0 * count(*) FILTER (WHERE NOT pending AND met)
             / NULLIF(count(*) FILTER (WHERE NOT pending), 0), 1) AS pct,
       count(*) FILTER (WHERE pending)                        AS pending
FROM per_req
GROUP BY week
ORDER BY week;

-- Per-requirement detail behind alpha_weekly (the hand-check list).
CREATE OR REPLACE VIEW alpha_requirement_detail AS
WITH req AS (
    SELECT requirement_id, role, raised_at,
           add_business_days(raised_at, 5, 'America/Los_Angeles') AS deadline
    FROM requirements
    WHERE account = 'ALPHA'
),
data_end AS (SELECT max(occurred_at) AS ts FROM events),
latest_sched AS (
    SELECT DISTINCT ON (e.requirement_id, e.candidate_id)
           e.requirement_id, e.candidate_id, e.occurred_at AS scheduled_at,
           NULLIF(e.data->>'slot_start', '')::timestamptz AS slot_start
    FROM events e
    JOIN req r ON r.requirement_id = e.requirement_id
    WHERE e.event_type = 'interview_scheduled'
    ORDER BY e.requirement_id, e.candidate_id,
             e.occurred_at DESC, e.event_id DESC
),
scored AS (
    SELECT s.requirement_id, s.candidate_id, s.scheduled_at, s.slot_start,
           s.scheduled_at <= r.deadline AS within_deadline,
           s.slot_start AT TIME ZONE 'America/Los_Angeles' AS slot_local,
           EXISTS (
               SELECT 1 FROM deployments d
               WHERE d.candidate_id = s.candidate_id
                 AND d.account <> 'ALPHA'
                 AND d.start_date
                     <= (s.scheduled_at AT TIME ZONE 'America/Los_Angeles')::date
                 AND COALESCE(d.end_date, 'infinity'::date)
                     >  (s.scheduled_at AT TIME ZONE 'America/Los_Angeles')::date
           ) AS deployed_elsewhere,
           r.deadline,
           (r.deadline > (SELECT ts FROM data_end)) AS pending
    FROM latest_sched s
    JOIN req r ON r.requirement_id = s.requirement_id
)
SELECT requirement_id, candidate_id, scheduled_at, slot_local,
       within_deadline, deployed_elsewhere,
       (within_deadline
        AND slot_local IS NOT NULL
        AND extract(isodow FROM slot_local) BETWEEN 1 AND 5
        AND slot_local::time >= time '09:00'
        AND slot_local::time <  time '17:00'
        AND NOT deployed_elsewhere) AS counts_toward_met,
       pending
FROM scored;

-- ---------------------------------------------------------------------
-- BETA: "at least 90% of deployed interns are still active on day 90"
-- (Europe/Berlin weeks). day90 = start_date + 90 days. Retained = the
-- deployment had not ended on or before day 90 (end_date > day90, or
-- still open). Denominator = deployments whose day 90 lands in the week.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW beta_weekly AS
WITH dep AS (
    SELECT deployment_id, candidate_id, start_date,
           start_date + 90 AS day90,
           end_date
    FROM deployments
    WHERE account = 'BETA'
),
per_dep AS (
    SELECT deployment_id, candidate_id, day90,
           -- Monday of the Mon-Sun week containing day90 (pure date math)
           day90 - (extract(isodow FROM day90)::int - 1) AS week,
           (end_date IS NULL OR end_date > day90) AS retained
    FROM dep
)
SELECT week,
       count(*)                                       AS deployments,
       count(*) FILTER (WHERE retained)               AS retained,
       round(100.0 * count(*) FILTER (WHERE retained)
             / count(*), 1)                           AS pct
FROM per_dep
WHERE week >= DATE '2026-10-05' AND week <= DATE '2026-11-29'
GROUP BY week
ORDER BY week;

-- Hand-check list: every BETA deployment whose day 90 falls in a week.
CREATE OR REPLACE VIEW beta_deployment_detail AS
SELECT d.deployment_id, d.candidate_id, d.start_date, d.day90, d.end_date,
       (d.end_date IS NULL OR d.end_date > d.day90) AS retained,
       d.day90 - (extract(isodow FROM d.day90)::int - 1) AS week
FROM (
    SELECT deployment_id, candidate_id, start_date,
           start_date + 90 AS day90, end_date
    FROM deployments
    WHERE account = 'BETA'
) d;

-- ---------------------------------------------------------------------
-- GAMMA: "interview no-shows below 10%" (Asia/Kolkata weeks).
-- Count every interview (latest schedule per candidate+requirement)
-- whose slot started in the week. A no-show = no interview_attended
-- event for that candidate and requirement. Reschedules: only the
-- latest slot counts.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW gamma_weekly AS
WITH req AS (
    SELECT requirement_id FROM requirements WHERE account = 'GAMMA'
),
latest_sched AS (
    SELECT DISTINCT ON (e.requirement_id, e.candidate_id)
           e.requirement_id,
           e.candidate_id,
           NULLIF(e.data->>'slot_start', '')::timestamptz AS slot_start
    FROM events e
    JOIN req r ON r.requirement_id = e.requirement_id
    WHERE e.event_type = 'interview_scheduled'
    ORDER BY e.requirement_id, e.candidate_id,
             e.occurred_at DESC, e.event_id DESC
),
iv AS (
    SELECT s.requirement_id, s.candidate_id, s.slot_start,
           date_trunc('week', s.slot_start
                      AT TIME ZONE 'Asia/Kolkata')::date AS week,
           EXISTS (
               SELECT 1 FROM events a
               WHERE a.event_type = 'interview_attended'
                 AND a.candidate_id = s.candidate_id
                 AND a.requirement_id = s.requirement_id
           ) AS attended
    FROM latest_sched s
    WHERE s.slot_start IS NOT NULL
)
SELECT week,
       count(*)                                       AS interviews,
       count(*) FILTER (WHERE NOT attended)           AS no_shows,
       round(100.0 * count(*) FILTER (WHERE NOT attended)
             / count(*), 1)                           AS no_show_pct
FROM iv
WHERE week >= DATE '2026-10-05' AND week <= DATE '2026-11-29'
GROUP BY week
ORDER BY week;

-- Hand-check list: every counted GAMMA interview with its outcome.
CREATE OR REPLACE VIEW gamma_interview_detail AS
WITH req AS (
    SELECT requirement_id FROM requirements WHERE account = 'GAMMA'
),
latest_sched AS (
    SELECT DISTINCT ON (e.requirement_id, e.candidate_id)
           e.requirement_id, e.candidate_id, e.occurred_at AS scheduled_at,
           NULLIF(e.data->>'slot_start', '')::timestamptz AS slot_start
    FROM events e
    JOIN req r ON r.requirement_id = e.requirement_id
    WHERE e.event_type = 'interview_scheduled'
    ORDER BY e.requirement_id, e.candidate_id,
             e.occurred_at DESC, e.event_id DESC
)
SELECT s.requirement_id, s.candidate_id, s.scheduled_at, s.slot_start,
       date_trunc('week', s.slot_start
                  AT TIME ZONE 'Asia/Kolkata')::date AS week,
       EXISTS (
           SELECT 1 FROM events a
           WHERE a.event_type = 'interview_attended'
             AND a.candidate_id = s.candidate_id
             AND a.requirement_id = s.requirement_id
       ) AS attended
FROM latest_sched s
WHERE s.slot_start IS NOT NULL;
