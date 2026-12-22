"""AntBox Deployment Desk — pipeline webhook ingestion service.

Endpoints:
    POST /webhooks/events   one pipeline event per call (raw JSON body)
    GET  /health            liveness + database reachability
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import db, store
from .events import EventError, normalize

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("ingest")

from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_pool()
    db.apply_schema()
    log.info("schema applied, pool ready")
    yield
    db.close_pool()


app = FastAPI(title="AntBox Deployment Desk", version="0.1.0",
              lifespan=lifespan)


@app.get("/health")
def health() -> JSONResponse:
    ok = db.healthcheck()
    return JSONResponse(
        status_code=200 if ok else 503,
        content={"status": "ok" if ok else "degraded", "db": "up" if ok else "down"},
    )


@app.post("/webhooks/events")
async def receive_event(request: Request) -> JSONResponse:
    raw_body = await request.body()

    try:
        event = normalize(raw_body)
    except EventError as exc:
        outcome = store.dead_letter(raw_body, exc.reason)
        log.warning("dead-lettered event (%s): %s", exc.reason,
                    raw_body[:200])
        return JSONResponse(
            status_code=400,
            content={"status": outcome, "reason": exc.reason},
        )

    outcome = store.store_event(event)
    log.info("event %s (%s/%s) -> %s for %s",
             event.event_id, event.schema_version, event.event_type,
             outcome, event.candidate_id)
    return JSONResponse(status_code=200, content={
        "status": outcome,
        "event_id": event.event_id,
        "event_type": event.event_type,
        "candidate_id": event.candidate_id,
    })
