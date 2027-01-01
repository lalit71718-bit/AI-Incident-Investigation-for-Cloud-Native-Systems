import os

import psycopg
import pytest
from throwaway import database

from app import db

# Tests run against a REAL PostgreSQL (docker compose up -d db), in a throwaway database.
ADMIN_URL = os.environ.get("AEGIS_TEST_ADMIN_URL", "postgresql://aegis:aegis_local_dev_only@localhost:5433/postgres")


@pytest.fixture(scope="module")  # a new database for every file: what one file leaves behind must not decide whether another one passes
def test_db_url():
    try:
        psycopg.connect(ADMIN_URL).close()
    except psycopg.OperationalError:
        pytest.skip("PostgreSQL not reachable: run `docker compose up -d db`")
    with database(ADMIN_URL, "aegis_test") as url:
        db.migrate(url)
        yield url
