# Promised numbers

Each partner's contract promises one number. These are the exact counting rules. Where a rule is silent, decide, and write your decision in ASSUMPTIONS.md.

## ALPHA (US software company), time zone America/Los_Angeles
**Promise:** every open requirement gets at least 3 interview-ready candidates within 5 business days.

- A requirement is **met** if at least 3 different candidates have an interview scheduled for it, where:
  - the interview was scheduled (the time the scheduling event happened) no later than 5 business days after the requirement was raised, counted in ALPHA's time zone (Monday to Friday, same clock time);
  - the interview slot starts between 09:00 and 17:00, Monday to Friday, in ALPHA's time zone;
  - the candidate was not in an active deployment at another partner when the interview was scheduled.
- If an interview was rescheduled, only the latest schedule counts (latest by when it happened, not by when it arrived).
- **Weekly number:** met requirements / requirements raised that week (Monday to Sunday, ALPHA's time zone).
- A requirement whose 5-business-day deadline falls after the end of the data is **pending**, not missed. Leave it out of the denominator.

## BETA (European fintech), time zone Europe/Berlin
**Promise:** at least 90% of deployed interns are still active on day 90.

- Day 90 of a deployment = start_date + 90 days.
- A deployment is **retained** if it had not ended on or before day 90.
- **Weekly number:** retained deployments / deployments whose day 90 falls in that week (Monday to Sunday).

## GAMMA (Indian healthtech), time zone Asia/Kolkata
**Promise:** interview no-shows below 10%.

- Count every interview whose slot started in the week (Monday to Sunday, IST). If an interview was rescheduled, only the latest slot counts.
- An interview is a **no-show** if there is no attended event for that candidate and requirement.
- **Weekly number:** no-shows / interviews whose slot started that week.

## Notes
- deployments.csv is a snapshot taken on 2026-10-04. Anything that happened after that (new deployments, interns leaving) arrives only as events.
- Weeks run from Monday 2026-10-05 to Sunday 2026-11-29.
