"""Database connections.

The database can be far from the API (the live one answers in roughly 0.2 s per round trip), so round trips are what make the site slow:
- connections are kept open in a pool, because opening one costs many round trips;
- statements are sent in pipeline mode, so BEGIN and statements whose result is not read travel together;
- read() skips the transaction, which saves the closing COMMIT."""
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from . import config

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"
FRESH_S = 30  # a connection used this recently is trusted without asking the server

_pools: dict[str, ConnectionPool] = {}
_lock = threading.Lock()


def _mark_used(conn) -> None:
    conn._aegis_used = time.monotonic()


def _check(conn) -> None:
    """A serverless database closes idle connections when it goes to sleep, so an old one is tested before use."""
    if time.monotonic() - getattr(conn, "_aegis_used", 0) > FRESH_S:
        ConnectionPool.check_connection(conn)


def _pool(url: str) -> ConnectionPool:
    with _lock:
        pool = _pools.get(url)
        if pool is None:
            pool = _pools[url] = ConnectionPool(
                url, min_size=3, max_size=8, timeout=30, max_idle=300, open=True,
                kwargs={"row_factory": dict_row, "prepare_threshold": None}, configure=_mark_used, reset=_mark_used, check=_check,
            )
        return pool


def close_pools() -> None:
    with _lock:
        pools = list(_pools.values())
        _pools.clear()
    for p in pools:
        p.close()


@contextmanager
def connect(url: str | None = None):
    """A transaction: committed at the end, rolled back on an exception."""
    with _pool(url or config.DATABASE_URL).connection() as conn, conn.pipeline():
        yield conn


@contextmanager
def read(url: str | None = None):
    """For SELECT only: every statement stands alone."""
    with _pool(url or config.DATABASE_URL).connection() as conn:
        conn.autocommit = True
        try:
            yield conn
        finally:
            if not conn.closed:
                conn.autocommit = False


def migrate(url: str | None = None) -> list[str]:
    """Applies migrations/*.sql in order, once each. Returns the versions applied now."""
    applied: list[str] = []
    # Not pooled: migration files hold several statements, which pipeline mode does not allow.
    with psycopg.connect(url or config.DATABASE_URL, row_factory=dict_row) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY, applied_at timestamptz DEFAULT now())")
        done = {r["version"] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
        for f in sorted(MIGRATIONS.glob("*.sql")):
            if f.name in done:
                continue
            conn.execute(f.read_text(encoding="utf8"))
            conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (f.name,))
            applied.append(f.name)
        conn.commit()
    return applied
