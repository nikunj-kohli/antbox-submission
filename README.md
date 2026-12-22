# AntBox Deployment Desk

Forward-deployed engineering for three partner accounts (ALPHA, BETA,
GAMMA). This repo ingests the partner pipeline webhooks into Postgres,
keeps a correct current stage per candidate, computes each account's
promised number per `contracts.md`, diagnoses what went wrong, and ships
a daily ops digest.

## Layout

```
app/            FastAPI ingestion service (webhooks -> Postgres)
sql/            schema.sql (tables) + views.sql (the three promised numbers)
scripts/        replay.py, load_reference.py, metrics.py, digest.py
tests/          pytest suite — make test
events/         raw webhook pack (input data, read-only)
account_config/ per-partner rules (YAML) — the config we are allowed to change
requirements.csv, deployments.csv, messages.jsonl, agent_traces.jsonl
contracts.md    the promised numbers and exact counting rules
comms/          reply to ALPHA + internal note
DIAGNOSIS.md    every cause, evidence, fix or bug report
PROOFS.md       hand-checkable counts + week-over-week explanations
ASSUMPTIONS.md, AI_USAGE.md
Dockerfile, docker-compose.yml, render.yaml, Makefile
```

## Setup

Requires Docker and Python 3.11+.

```sh
make setup      # docker compose up -d --build; waits for /health
pip install -r requirements-dev.txt   # for the test suite (or use .venv)
make test       # pytest — 36 tests
```

For local (non-Docker) runs copy `.env.example` to `.env` and point
`DATABASE_URL` at your Postgres; `pip install -r requirements.txt -r requirements-dev.txt`.

## Replay the pack

```sh
make replay     # POSTs every raw line of events/*.jsonl to the endpoint
```

Verified: replaying the whole pack twice leaves the database identical
(5,294 stored + 351 duplicates + 31 dead-lettered = 5,676 lines; second
run adds zero rows).

## The three numbers

```sh
make metrics    # loads reference data, applies views, prints weekly table
```

One SQL view per account in `sql/views.sql`: `alpha_weekly`,
`beta_weekly`, `gamma_weekly`, plus `*_detail` views that list the
candidates/deployments/interviews behind every figure (see PROOFS.md).

## Daily digest

```sh
make digest     # flags stuck candidates, dual-active deployments,
                # and messages sent outside working hours
make digest ARGS=--llm   # optional LLM prose; grounded to DB facts
```

## Deployment (P2)

`render.yaml` is a Render blueprint (web service + Postgres). Create a
Blueprint from this repo to deploy; set `DATABASE_URL` from the attached
database. Live URL and screen recording are manual steps — see Known gaps.

## What we found (one paragraph)

ALPHA's promise broke twice: an ops-bot timezone sync flipped
`alpha.yaml` to IST on Oct 26, so interview slots and partner notices
landed in Indian hours (reverted); and the matching agent interviews
candidates already deployed at other partners because
`exclude_stages:["deployed"]` checks pipeline stage, not active
deployments (engineering bug filed). BETA dropped its sprint-score
floor 65→40 in July and the weaker cohort leaves before day 90
(restored). GAMMA switched to a WhatsApp reminder template Meta never
approved — 111 reminders failed, no-shows hit 33% (reverted to v2).
Details and evidence: DIAGNOSIS.md.

## Known gaps

- Live deploy + screen recording: `render.yaml` is ready but needs a
  Render account; the recording is a manual capture step.
- ALPHA's deployed-candidate bug is filed, not fixed — it needs an
  engineering change to `search_candidates`.
- Upstream emitters still produce ~0.5% malformed events (dead-lettered
  correctly); source-side validation is an engineering ask.
