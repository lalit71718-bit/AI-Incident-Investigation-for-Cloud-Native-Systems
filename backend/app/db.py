from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from . import config

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"


@contextmanager
def connect(url: str | None = None):
    with psycopg.connect(url or config.DATABASE_URL, row_factory=dict_row) as conn:
        yield conn


def migrate(url: str | None = None) -> list[str]:
    """Applies migrations/*.sql in order, once each. Returns the versions applied now."""
    applied: list[str] = []
    with connect(url) as conn:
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
