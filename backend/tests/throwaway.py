"""Databases that a test run creates for itself and removes again."""
import time
import uuid
from contextlib import contextmanager

import psycopg


def drop(admin, name: str, patience: float = 30) -> None:
    """Deletes one database, also while something is still connected to it.

    WITH (FORCE) is not used: a normal user may not end PostgreSQL's own background worker (autovacuum), and then FORCE fails by chance. A plain
    DROP DATABASE lets the server stop that worker itself, so here only our own connections are ended first."""
    admin.execute(f'ALTER DATABASE "{name}" ALLOW_CONNECTIONS false')  # nothing new comes in while we clean up
    until = time.monotonic() + patience
    while True:
        admin.execute("SELECT pg_terminate_backend(pid, 5000) FROM pg_stat_activity WHERE datname=%s AND usename=current_user AND pid<>pg_backend_pid()", (name,)).fetchall()
        try:
            admin.execute(f'DROP DATABASE "{name}"')
            return
        except psycopg.errors.ObjectInUse:  # the server itself has already waited 5 seconds for the others
            if time.monotonic() > until:
                raise


@contextmanager
def database(admin_url: str, prefix: str):
    """A new database with a random name. Afterwards exactly this one is deleted, never any other, also not one with a similar name."""
    name = f"{prefix}_{uuid.uuid4().hex}"
    assert len(name) <= 63, "PostgreSQL would cut the name"
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')  # if this fails, there is nothing of ours to delete
        try:
            yield admin_url.rsplit("/", 1)[0] + "/" + name
        finally:
            drop(admin, name)
