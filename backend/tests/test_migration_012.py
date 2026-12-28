"""Migration 012: on an empty database, as an upgrade of a Stage 2.2 database with data, and its removal by hand."""
import json
import uuid

import psycopg
import pytest
from telemetry_data import moment
from test_migration_010 import REMOVE, content, fill, new_work, query, schema, url  # noqa: F401

from app import db

REMEDIATION = "012_remediation.sql"
UNDO = db.MIGRATIONS / "rollback" / "012_remove.sql"
OLD = {"incidents": "id, title, org_id, started_at", "investigations": "id, org_id, incident_id, steps, hypotheses", "investigation_snapshots": "investigation_id, content, sha256", "audit_log": "id, org_id, incident_id, action, detail", "telemetry_records": "id, org_id, ts, service", "incident_links": "id, org_id, relation", "decisions": "id, org_id"}


@pytest.fixture(autouse=True)
def only_these(monkeypatch, tmp_path_factory):
    """Migrations up to 012. The later ones have their own tests."""
    d = tmp_path_factory.mktemp("until_012")
    for f in db.MIGRATIONS.glob("*.sql"):
        if f.name <= REMEDIATION:
            (d / f.name).write_bytes(f.read_bytes())
    monkeypatch.setattr(db, "MIGRATIONS", d)


@pytest.fixture()
def stage22(url, monkeypatch, tmp_path):  # noqa: F811
    for f in db.MIGRATIONS.glob("*.sql"):
        if f.name < REMEDIATION:
            (tmp_path / f.name).write_bytes(f.read_bytes())
    newest = db.MIGRATIONS / REMEDIATION
    monkeypatch.setattr(db, "MIGRATIONS", tmp_path)  # later migrations have their own tests
    assert db.migrate(url)[-1].startswith("011")
    (tmp_path / REMEDIATION).write_bytes(newest.read_bytes())
    return url


def request(url, org, iid, rid):  # noqa: F811
    q, person = str(uuid.uuid4()), str(uuid.uuid4())
    query(url, "INSERT INTO remediation_requests (id,org_id,incident_id,investigation_id,hypothesis_index,action_id,target,environment,risk,recommendation,recommendation_sha256,requested_by,requested_by_id) VALUES (%s,%s,%s,%s,0,'restart-service','orders','staging','medium','{}',encode(sha256('{}'),'hex'),'ana',%s)", q, org, iid, rid, person)
    return q


def test_up_down_and_up_again(stage22):
    before = schema(stage22)
    assert db.migrate(stage22) == [REMEDIATION] and db.migrate(stage22) == []
    up = schema(stage22)
    query(stage22, UNDO.read_text(encoding="utf8"))
    assert schema(stage22) == before != up
    assert db.migrate(stage22) == [REMEDIATION] and schema(stage22) == up


def test_a_new_database_is_the_same_as_an_upgraded_one(stage22):
    from conftest import ADMIN_URL
    from throwaway import database

    db.migrate(stage22)
    with database(ADMIN_URL, "aegis_mig") as other:
        db.migrate(other)
        assert schema(other) == schema(stage22)
        db.close_pools()


def test_the_upgrade_keeps_the_data_of_stage_2_2(stage22):
    org = fill(stage22)
    rid = new_work(stage22, org, "sub-new")
    tables = {t: c for t, c in OLD.items() if query(stage22, "SELECT to_regclass(%s) IS NOT NULL", t)[0][0]}
    assert len(tables) >= 6
    before = content(stage22, tables)
    db.migrate(stage22)
    assert content(stage22, tables) == before
    request(stage22, org, "sub-new", rid)
    with pytest.raises(psycopg.Error):  # wrong order: nothing is changed
        query(stage22, REMOVE.read_text(encoding="utf8"))
    assert query(stage22, "SELECT count(*) FROM remediation_requests")[0][0] == 1
    query(stage22, UNDO.read_text(encoding="utf8"))
    assert content(stage22, tables) == before


def test_a_request_needs_an_investigation_of_the_same_incident_and_company(stage22):
    org = fill(stage22)
    rid = new_work(stage22, org, "sub-new")
    db.migrate(stage22)
    for args in ((str(uuid.uuid4()), "sub-new", rid), (org, "sub-old", rid), (org, "sub-new", str(uuid.uuid4()))):
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            request(stage22, *args)
    request(stage22, org, "sub-new", rid)
    with pytest.raises(psycopg.errors.UniqueViolation):  # the same action twice at once
        request(stage22, org, "sub-new", rid)
    assert json.loads(query(stage22, "SELECT recommendation FROM remediation_requests")[0][0]) == {} and moment()
