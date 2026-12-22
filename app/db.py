"""Postgres access. One small pool, plain SQL — no ORM."""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

DEFAULT_DSN = "postgresql://antbox:antbox@localhost:5432/antbox"
SCHEMA_PATH = Path(__file__).resolve().parent.parent / "sql" / "schema.sql"

_pool: ConnectionPool | None = None


def dsn() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_DSN)


def init_pool() -> None:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(dsn(), min_size=1, max_size=5, open=True,
                               kwargs={"row_factory": dict_row})


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def connection():
    """Borrow a connection from the pool."""
    if _pool is None:
        init_pool()
    return _pool.connection()


def apply_schema() -> None:
    with connection() as conn, conn.cursor() as cur:
        cur.execute(SCHEMA_PATH.read_text())
        conn.commit()


def healthcheck() -> bool:
    try:
        with connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False
