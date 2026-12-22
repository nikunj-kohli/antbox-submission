# Internal note — ALPHA situation (5 lines)

1. Two causes confirmed: ops-bot flipped alpha.yaml timezone to IST on Oct 26 (reverted today); matcher interviews already-deployed candidates because exclude_stages only checks stage, not active deployments (engineering bug filed, needs deployments-table check in search_candidates).
2. Impact: ALPHA met 5/6 weekly through Oct 19, then 4,1,3,1; timezone fix alone recovers most weeks; dep-bug wasted 22 slots / 14 reqs since Nov 4; 94/145 partner notices went out at night.
3. BETA: min_sprint_score was cut 65→40 in July; sub-65 interns leave before day 90 (retention 55–88% vs 100% counterfactual at 65) — restored today.
4. GAMMA: reminder_template v3 isn't Meta-approved; 111 reminders failed since Oct 20, no-shows hit 33% — reverted to v2 today.
5. Needs from team: engineering ETA on the deployments-exclusion bug; ops to review the bulk-sync that touched alpha.yaml; marketing to resubmit v3 copy through Meta.
