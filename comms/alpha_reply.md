# Reply to ALPHA (send as the account owner)

**To:** Dana Whitfield <dana.whitfield@alpha.example>
**Subject:** Re: Interview pipeline - this is not working

Hi Dana,

You're right, and I'm sorry. Two separate problems hit your account, and I've traced both.

First, on Oct 26 an internal config sync switched your account's timezone to IST by mistake. Since then we booked slots at Indian business hours — interviews at 8:30pm, midnight, even weekends — and notices went out at 9am IST, your evening. Only about half your slots since then landed inside 9am–5pm Pacific on a weekday, and 94 of 145 notices arrived outside your working hours. We reverted the timezone on Dec 22; booking and notices are back on Pacific time.

Second, our matching tool interviewed candidates already deployed with other companies through us — the situation your engineer flagged. Since Nov 4, 22 slots across 14 requirements went to people in active placements elsewhere. This is an engineering bug, not a setting: our filter checks pipeline stage, which moves once a deployed candidate re-enters the funnel. It's filed with engineering; until it ships I'll screen scheduled candidates against active deployments manually.

On your promised number: we hit it in 5 of 6 requirements a week through mid-October, then fell to as low as 1 of 6 in November. Recounting with the timezone fixed recovers most weeks to 4–6 of 6; the deployed-candidate bug is the remaining drag.

Next update Friday Jan 2 with the week's numbers.

— The AntBox deployment desk
