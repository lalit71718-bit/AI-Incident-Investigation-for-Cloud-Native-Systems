"""The cleanup of the test databases itself."""
import psycopg
import pytest
import throwaway
from conftest import ADMIN_URL
from throwaway import database


def names(like="throw%"):
    with psycopg.connect(ADMIN_URL) as c:
        return {r[0] for r in c.execute("SELECT datname FROM pg_database WHERE datname LIKE %s", (like,))}


def test_only_its_own_database_is_deleted(test_db_url):
    with database(ADMIN_URL, "throw") as mine:
        me = mine.rsplit("/", 1)[1]
        with database(ADMIN_URL, me[:20]) as other, psycopg.connect(other) as kept:  # a name that begins like ours, with an open connection
            near = other.rsplit("/", 1)[1]
            with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
                throwaway.drop(admin, me)
                assert me not in names() and near in names() and test_db_url.rsplit("/", 1)[1] in names("aegis_test%")
                assert kept.execute("SELECT 1").fetchone() == (1,)
                admin.execute(f'CREATE DATABASE "{me}"')  # so that the end of the block has something to delete
    assert not {me, near} & names()


def test_open_connections_and_a_failed_test_do_not_keep_a_database():
    with pytest.raises(ZeroDivisionError), database(ADMIN_URL, "throw") as url:
        name, busy = url.rsplit("/", 1)[1], psycopg.connect(url)
        busy.execute("CREATE TABLE t (x int)")  # in an open transaction
        1 / 0
    assert name not in names()
    with pytest.raises(psycopg.OperationalError):
        busy.execute("SELECT 1")


def test_nothing_is_deleted_that_was_not_created(monkeypatch):
    with database(ADMIN_URL, "throw") as url:
        name = url.rsplit("/", 1)[1]
        monkeypatch.setattr(throwaway.uuid, "uuid4", lambda: type("U", (), {"hex": name.split("_")[1]}))
        with pytest.raises(psycopg.errors.DuplicateDatabase), database(ADMIN_URL, "throw"):
            pass
        assert name in names()
