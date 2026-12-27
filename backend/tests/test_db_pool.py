import psycopg
import pytest

from app import db


@pytest.fixture()
def url(test_db_url):
    yield test_db_url
    db.close_pools()


def test_connections_are_reused(url):
    db._pool(url).wait()  # its first 3 connections; asked earlier, the pool rightly opens a 4th one, and the count would depend on the speed of the computer
    pids = set()
    for _ in range(12):
        with db.read(url) as c:
            pids.add(c.execute("SELECT pg_backend_pid() AS p").fetchone()["p"])
    assert len(pids) <= 3


def test_survives_the_database_closing_idle_connections(url, monkeypatch):
    with db.read(url) as c:
        c.execute("SELECT 1")
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid()")
    monkeypatch.setattr(db, "FRESH_S", 0)  # as if the connections had been idle for a while
    with db.connect(url) as c:
        assert c.execute("SELECT 1 AS x").fetchone()["x"] == 1


def test_transaction_rolls_back_on_error_and_commits_otherwise(url):
    with db.connect(url) as c:
        c.execute("CREATE TABLE IF NOT EXISTS pool_t (x int)")
    with pytest.raises(RuntimeError), db.connect(url) as c:
        c.execute("INSERT INTO pool_t VALUES (1)")
        raise RuntimeError("stop")
    with db.connect(url) as c:
        c.execute("INSERT INTO pool_t VALUES (2)")
    with db.read(url) as c:
        assert [r["x"] for r in c.execute("SELECT x FROM pool_t").fetchall()] == [2]


def test_failed_statement_in_a_pipeline_is_not_swallowed(url):
    with pytest.raises(psycopg.Error), db.connect(url) as c:
        c.execute("INSERT INTO no_such_table VALUES (1)")
