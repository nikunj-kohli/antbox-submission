# AI usage

- Devin (SWE-2 Flash) wrote the initial scaffold and code: `app/`,
  `sql/`, `scripts/`, the pytest suite, Dockerfile, compose file, Makefile,
  `DIAGNOSIS.md`, `PROOFS.md`, `comms/`, `render.yaml`.
- I (Nikunj) directed scope and priorities, and verified behaviour against
  the real pack (replay counts, metric spot-checks, digest output).

Places where the tool was wrong and how it was caught:

- The first draft of `test_alpha_met_requires_three_distinct_candidates`
  asserted every requirement with any valid interview had >= 3 — pytest
  failed immediately because requirements legitimately finish with 1-2
  valid interviews (that is what "missed" means). Rewrote it as a
  hand-checkable case (R-ALPHA-023: 2 valid of 6 scheduled).
- The digest's first "stuck candidate" pass flagged ~2,000 rows because
  terminal/top-of-funnel stages were included; caught by eyeballing the
  output, fixed by restricting to active pipeline stages.
- A diagnostic query for GAMMA "no reminder" interviews initially
  suggested a 100% no-show rate; the slots were all in December, outside
  the contract window — an artifact of my own unbounded query, caught on
  review before it reached DIAGNOSIS.md.
