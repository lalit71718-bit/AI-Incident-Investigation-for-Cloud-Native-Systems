import os
import uuid

import psycopg
import pytest

# Tests run against a REAL PostgreSQL (docker compose up -d db), in a throwaway database.
ADMIN_URL = os.environ.get("AEGIS_TEST_ADMIN_URL", "postgresql://aegis:aegis_local_dev_only@localhost:5433/postgres")


@pytest.fixture(scope="session")
def test_db_url():
    name = "aegis_test_" + uuid.uuid4().hex[:8]
    try:
        admin = psycopg.connect(ADMIN_URL, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("PostgreSQL not reachable: run `docker compose up -d db`")
    admin.execute(f"CREATE DATABASE {name}")
    url = ADMIN_URL.rsplit("/", 1)[0] + "/" + name
    yield url
    admin.execute(f"DROP DATABASE {name} WITH (FORCE)")
    admin.close()
