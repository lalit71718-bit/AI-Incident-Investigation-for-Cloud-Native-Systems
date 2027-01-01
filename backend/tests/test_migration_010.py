"""Migrations 010 and 011: forward, removal by hand, and forward again, on an empty database and with data of Stage 2.1."""
import re
import uuid

import psycopg
import pytest
from conftest import ADMIN_URL
from psycopg.types.json import Jsonb
from telemetry_data import log, metric, moment, put, span
from throwaway import database

from app import db, repo
from app.intelligence import snapshots

NEW, LINKS = "010_investigation_intelligence.sql", "011_related_incidents.sql"
REMOVE = db.MIGRATIONS / "rollback" / "010_remove.sql"


@pytest.fixture(autouse=True)
def only_these(monkeypatch, tmp_path_factory):
    """Migrations up to 011. The later ones have their own tests, and 012 has to be removed before 010 can be."""
    d = tmp_path_factory.mktemp("until_011")
    for f in db.MIGRATIONS.glob("*.sql"):
        if f.name <= LINKS:
            (d / f.name).write_bytes(f.read_bytes())
    monkeypatch.setattr(db, "MIGRATIONS", d)


@pytest.fixture()
def url():
    with database(ADMIN_URL, "aegis_mig") as url:
        yield url
        db.close_pools()


@pytest.fixture()
def stage21(url, monkeypatch, tmp_path):
    """The database as Stage 2.1 left it."""
    for f in db.MIGRATIONS.glob("*.sql"):
        if f.name < NEW:
            (tmp_path / f.name).write_bytes(f.read_bytes())
    with monkeypatch.context() as m:
        m.setattr(db, "MIGRATIONS", tmp_path)
        assert db.migrate(url)[-1].startswith("009")
    return url


def query(url, q, *p):
    with psycopg.connect(url, autocommit=True) as c:
        r = c.execute(q, p or None)
        return r.fetchall() if r.description else None


def schema(url):
    """Every column, rule, index, trigger and function of the database."""
    return [query(url, q) for q in (
        "SELECT table_name, column_name, data_type, is_nullable, column_default FROM information_schema.columns WHERE table_schema='public' ORDER BY 1, 2",
        "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE connamespace='public'::regnamespace AND contype <> 'n' ORDER BY 1, 2",
        "SELECT tablename, indexdef FROM pg_indexes WHERE schemaname='public' ORDER BY 1, 2",
        "SELECT tgrelid::regclass::text, tgname, tgenabled::text FROM pg_trigger WHERE NOT tgisinternal ORDER BY 1, 2",
        "SELECT proname, md5(prosrc) FROM pg_proc WHERE pronamespace='public'::regnamespace ORDER BY 1")]


def content(url, tables):
    """A checksum over all rows of each table, only over the columns that existed in Stage 2.1."""
    return {t: query(url, f"SELECT count(*), md5(coalesce(string_agg(md5(ROW({cols})::text), '' ORDER BY ROW({cols})::text), '')) FROM {t}")[0] for t, cols in tables.items()}


def fill(url):
    """Company, incidents, a run, a decision, the audit log and telemetry, as Stage 2.1 stores them."""
    org, cid = str(uuid.uuid4()), str(uuid.uuid4())
    with psycopg.connect(url, row_factory=psycopg.rows.dict_row) as c:
        repo.seed_fixtures(c)
        c.execute("INSERT INTO organizations (id,name) VALUES (%s,'Company A')", (org,))
        repo.save_incident(c, {"id": "sub-old", "title": "old", "window": "w", "alerts": ["a: b"], "telemetry": [{"id": "l1", "kind": "log", "service": "a", "ts": "10:00", "text": "x"}]}, "submitted", org_id=org)
        repo.save_investigation(c, org, "sub-old", {"mode": "rules", "redactions": 0, "tokensApprox": 0, "latencyMs": 1, "steps": [], "hypotheses": []})
        repo.add_audit(c, org, "sub-old", "investigation_run", "x")
        repo.add_decision(c, org, "sub-old", "confirm", "x", 0, None)
        c.execute("INSERT INTO telemetry_connections (id,org_id,name,environment,data_class,token_hash,token_hint,created_by) VALUES (%s,%s,'Shop','staging','synthetic',%s,'abcd','x')", (cid, org, uuid.uuid4().hex))
    t = moment(60)
    put(url, org, cid, [log("orders", t), span("orders", t, 1, 1), metric("orders", t, "up", 1)])
    return org


def new_work(url, org, iid):
    """Uses everything that migration 010 added."""
    with db.connect(url) as c:
        repo.save_incident(c, {"id": iid, "title": "new", "window": "w", "alerts": ["a"], "telemetry": []}, "submitted", org_id=org, scope={"startedAt": moment(61), "endedAt": moment(50), "environment": "staging", "source": "synthetic"})
        rid = repo.save_investigation(c, org, iid, {"mode": "telemetry", "redactions": 0, "tokensApprox": 0, "latencyMs": 1, "steps": [], "hypotheses": []})
        snapshots.save(c, org, iid, rid, "test", moment(), {"a": 1})
        repo.save_incident(c, {"id": iid + "b", "title": "new", "window": "w", "alerts": ["a"], "telemetry": []}, "submitted", org_id=org)
        other = repo.save_investigation(c, org, iid + "b", {"mode": "telemetry", "redactions": 0, "tokensApprox": 0, "latencyMs": 1, "steps": [], "hypotheses": []})
        snapshots.save(c, org, iid + "b", other, "test", moment(), {"a": 1})
        c.execute("INSERT INTO incident_links (id,org_id,incident_a,incident_b,kind,relation,points,investigation_a,investigation_b,reasons) VALUES (gen_random_uuid(),%s,%s,%s,'similar','shared cause',70,%s,%s,%s)", (org, iid, iid + "b", rid, other, Jsonb({})))
        c.execute("INSERT INTO run_quota VALUES (%s, ARRAY[now()])", (org,))
        c.execute("INSERT INTO run_leases VALUES (%s,%s,gen_random_uuid(),now(),now() + interval '1 minute')", (iid, org))
        return rid


def test_an_empty_database(stage21):
    before = schema(stage21)
    assert db.migrate(stage21) == [NEW, LINKS] and db.migrate(stage21) == []
    up = schema(stage21)
    assert up != before
    query(stage21, REMOVE.read_text(encoding="utf8"))
    assert schema(stage21) == before
    assert db.migrate(stage21) == [NEW, LINKS] and schema(stage21) == up


def test_a_database_with_data_of_stage_2_1(stage21, monkeypatch):
    url = stage21
    org = fill(url)
    cols = {}
    for t, c in query(url, "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema='public' AND table_name <> 'schema_migrations' ORDER BY table_name, ordinal_position"):
        cols.setdefault(t, []).append(f"{t}.{c}")
    cols = {t: ",".join(c) for t, c in cols.items()}
    before, old_schema = content(url, cols), schema(url)
    files = query(url, "SELECT relname, relfilenode FROM pg_class WHERE relkind='r' AND relnamespace='public'::regnamespace ORDER BY 1")
    assert before["telemetry_records"][0] == 3 and before["incidents"][0] >= 2

    assert db.migrate(url) == [NEW, LINKS]
    assert content(url, cols) == before                                      # nothing changed
    assert dict(files).items() <= dict(query(url, "SELECT relname, relfilenode FROM pg_class WHERE relkind='r'")).items()  # and no table was rewritten
    assert query(url, "SELECT count(*) FROM incidents WHERE num_nonnulls(started_at, ended_at, environment, data_class) > 0")[0][0] == 0
    new_work(url, org, "sub-new1")
    with psycopg.connect(url, row_factory=psycopg.rows.dict_row) as c:
        assert repo.get_incident(c, org, "sub-old")["scope"] is None and repo.get_incident(c, org, "sub-new1")["scope"]["environment"] == "staging"

    query(url, REMOVE.read_text(encoding="utf8"))
    assert schema(url) == old_schema
    after = content(url, cols)
    assert {t for t in before if after[t] != before[t]} == {"incidents", "investigations"}  # the new incident and its run stay
    assert (after["incidents"][0], after["investigations"][0]) == (before["incidents"][0] + 2, before["investigations"][0] + 2)

    assert db.migrate(url) == [NEW, LINKS]                                         # second upgrade
    assert content(url, cols) == after
    rid = new_work(url, org, "sub-new2")
    with db.read(url) as c:
        assert snapshots.load(c, org, "sub-new2", rid)["checksumOk"]
        assert repo.get_incident(c, org, "sub-new1")["scope"] is None      # its time and environment were removed with the migration


def test_migration_011_alone_and_back(stage21, monkeypatch, tmp_path):
    """A database that already has 010 with an accepted link keeps it when 011 is removed, and 011 changes nothing else."""
    url = stage21
    org = fill(url)
    for f in db.MIGRATIONS.glob("*.sql"):
        if f.name < LINKS:
            (tmp_path / f.name).write_bytes(f.read_bytes())
    with monkeypatch.context() as m:
        m.setattr(db, "MIGRATIONS", tmp_path)
        assert db.migrate(url) == [NEW]
    before = schema(url)
    assert db.migrate(url) == [LINKS]
    new_work(url, org, "sub-n")
    query(url, "UPDATE incident_links SET state='accepted', decided_by='x', decided_at=now(), revision=2")
    query(url, (REMOVE.parent / "011_remove.sql").read_text(encoding="utf8"))
    assert schema(url) == before
    assert query(url, "SELECT incident_a, incident_b, kind, state, decided_by FROM incident_links") == [("sub-n", "sub-nb", "similar", "accepted", "x")]
    query(url, "DELETE FROM incident_links")
    assert db.migrate(url) == [LINKS]


def test_a_failed_upgrade_changes_nothing(stage21, monkeypatch, tmp_path):
    before = schema(stage21)
    (tmp_path / NEW).write_text((db.MIGRATIONS / NEW).read_text(encoding="utf8") + "\nSELECT 1/0;", encoding="utf8")
    monkeypatch.setattr(db, "MIGRATIONS", tmp_path)
    with pytest.raises(psycopg.errors.DivisionByZero):
        db.migrate(stage21)
    assert schema(stage21) == before


def test_the_removal_never_runs_by_itself():
    assert all((REMOVE.parent / f"{n}_remove.sql").exists() for n in ("010", "011")) and REMOVE.name not in {f.name for f in db.MIGRATIONS.glob("*.sql")}
    text = re.sub(r"--.*", "", (db.MIGRATIONS / NEW).read_text(encoding="utf8"))
    assert not re.search(r"\b(DROP|UPDATE\s+\w+\s+SET|DELETE\s+FROM|TRUNCATE\s+\w+;)", text)
