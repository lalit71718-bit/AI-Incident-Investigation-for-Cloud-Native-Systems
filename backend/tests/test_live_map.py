"""The live map of any platform, over the real tables and the real address. The names are invented: no name may be special."""
from datetime import timedelta

import psycopg
import pytest
from telemetry_data import log, moment, put, span
from test_tenancy import app, join, person  # noqa: F401

from app import live_map



@pytest.fixture()
def firm(app, test_db_url):  # noqa: F811
    live_map.forget()
    f = type("Firm", (), {})()
    f.boss, f.url, f.n, f.app = person(app, "ana", "Blue Clinic"), test_db_url, 0, app

    def connect(env="staging", source="live", who=None):
        c = (who or f.boss).post("/api/telemetry/connections", json={"name": env, "environment": env, "source": source}).json()
        return c["connection"]["id"] if "connection" in c else c["id"]

    def send(rows, env="staging", source="live", connection=None):
        put(f.url, f.boss.org, connection or f.connection, rows, environment=env, source=source)
        with psycopg.connect(f.url) as c:
            c.execute("UPDATE telemetry_connections SET last_received_at=now() WHERE id=%s", (connection or f.connection,))
            c.execute("UPDATE telemetry_sources SET accepted=1 WHERE connection_id=%s", (connection or f.connection,))
        live_map.forget()

    def chain(steps, minutes, count=30, start=0.0):
        """Requests spread over `minutes`, ending `start` minutes ago. steps: (service, kind, parent's place, more for span())."""
        rows = []
        for i in range(count):
            f.n += 1
            ts = moment(start + minutes * (i + 0.5) / count)
            for k, (service, kind, parent, more) in enumerate(steps):
                more = more(i) if callable(more) else more
                rows.append(span(service, ts + timedelta(milliseconds=k), f.n, f.n * 10 + k + 1, f.n * 10 + parent + 1 if parent is not None else None, kind=kind, **more))
        return rows

    def look(who=None, **q):
        r = (who or f.boss).get("/api/telemetry/map", params=q)
        assert r.status_code == 200, r.text
        m = r.json()
        m["by"] = {n["id"]: n for n in m["nodes"]}
        m["calls"] = {(e["from"], e["to"]): e for e in m["edges"]}
        return m

    f.connect, f.send, f.chain, f.look = connect, send, chain, look
    f.connection = connect()
    return f


CLINIC = [("reception", "server", None, {}), ("reception", "client", 0, {"server__address": "10.0.0.7", "server__port": "8080"}), ("records", "server", 1, {}), ("records", "client", 2, {"db__system": "oracle"}),
          ("records", "client", 2, {"url__full": "https://lab.example.org/v1/blood?patient=17"})]


def test_a_platform_draws_itself(firm):
    firm.send(firm.chain(CLINIC, 4))
    m = firm.look()
    assert {n["id"]: (n["kind"], n["state"]) for n in m["nodes"]} == {"visitors": ("visitors", "ok"), "reception": ("service", "ok"), "records": ("service", "ok"), "db:oracle": ("database", "ok"), "lab.example.org": ("other", "ok")}
    assert set(m["calls"]) == {("visitors", "reception"), ("reception", "records"), ("records", "db:oracle"), ("records", "lab.example.org")}
    assert all(e["calls"] == 30 and e["errors"] == 0 and not e["bad"] for e in m["edges"])
    assert m["deepest"] == [] and m["data"] == "arriving" and m["traces"] and not m["shortened"] and m["incidentId"] is None
    assert "patient" not in str(m)  # only the name of the other system, never the address with its values


def test_the_part_where_the_trouble_starts(firm):
    bad = {"status": "error", "code": 500}
    firm.send(firm.chain(CLINIC, 20, start=6))
    firm.send(firm.chain([(s, k, p, more | (bad if i < 3 else {"status": "error"} if i == 3 else {})) for i, (s, k, p, more) in enumerate(CLINIC)], 3))
    m = firm.look()
    assert m["deepest"] == ["db:oracle"]
    assert {i for i, n in m["by"].items() if n["state"] == "trouble"} == {"reception", "records", "db:oracle"}
    assert m["calls"]["records", "db:oracle"]["bad"] and not m["calls"]["records", "lab.example.org"]["bad"] and "fail" in m["by"]["db:oracle"]["short"]


def test_a_stopped_service_keeps_its_place(firm):
    """Nobody answers at the address of `records` any more. The map must not show an unknown address instead."""
    firm.send(firm.chain(CLINIC, 20, start=6))
    firm.send(firm.chain([("reception", "server", None, {"status": "error", "code": 500}), ("reception", "client", 0, CLINIC[1][3] | {"status": "error"})], 3))
    m = firm.look()
    assert "10.0.0.7:8080" not in m["by"] and m["deepest"] == ["records"] and m["by"]["records"]["short"] == "100% fail"
    assert m["by"]["db:oracle"]["state"] == "quiet"  # nobody uses it now: neither healthy nor broken


def test_slow_and_a_few_failures(firm):
    firm.send(firm.chain([(s, k, p, more | {"ms": 60 - 10 * i}) for i, (s, k, p, more) in enumerate(CLINIC)], 20, start=6))
    firm.send(firm.chain([(s, k, p, (lambda i, more=more, n=n: more | {"ms": 2000 - 10 * n if n != 3 else 30} | ({"status": "error"} if n == 3 and i < 3 else {}))) for n, (s, k, p, more) in enumerate(CLINIC)], 4))
    m = firm.look()
    assert m["deepest"] == ["lab.example.org"] and m["by"]["lab.example.org"]["short"].startswith("slow, 2.0 s")
    assert m["by"]["db:oracle"]["state"] == "ok" and "3 of them failed" in m["by"]["db:oracle"]["text"]  # counted and said, but no alarm


def test_a_queue_and_a_nested_database_step(firm):
    firm.send(firm.chain([("desk", "server", None, {}), ("desk", "producer", 0, {"messaging__system": "rabbitmq"}), ("desk", "client", 0, {"db__system": "mysql"}), ("desk", "client", 2, {"db__system": "mysql"})], 4))
    firm.send(firm.chain([("printer", "consumer", None, {"messaging__system": "rabbitmq"})], 4))
    m = firm.look()
    assert set(m["calls"]) == {("visitors", "desk"), ("desk", "queue:rabbitmq"), ("queue:rabbitmq", "printer"), ("desk", "db:mysql")}
    assert m["calls"]["desk", "db:mysql"]["calls"] == 30  # a library inside a library is one call
    assert m["by"]["queue:rabbitmq"]["kind"] == "queue"


def test_logs_alone_give_parts_without_arrows(firm):
    firm.send([log("till", moment(1), severity="INFO")])
    m = firm.look()
    assert [(n["id"], n["state"]) for n in m["nodes"]] == [("till", "ok")] and m["edges"] == [] and not m["traces"]


def test_only_a_website_or_nothing(firm):
    assert firm.look() | {"by": 0, "calls": 0, "at": 0} == {"at": 0, "by": 0, "calls": 0, "nodes": [], "edges": [], "deepest": [], "incidentId": None, "shortened": False, "data": "none", "traces": False,
                                                              "place": {"environment": "staging", "source": "live"}, "places": [{"environment": "staging", "source": "live"}]}
    with psycopg.connect(firm.url) as c:
        c.execute("INSERT INTO live_checks (id,org_id,name,url,state,created_by) VALUES (gen_random_uuid(),%s,'Front page','https://clinic.example.com/','down','ana')", (firm.boss.org,))
    m = firm.look()
    site = m["nodes"][1]
    assert (site["name"], site["kind"], site["state"]) == ("Front page", "website", "trouble") and m["deepest"] == [site["id"]] and not m["traces"] and m["edges"][0]["bad"]


def test_a_sign_of_the_detection_that_the_map_cannot_measure(firm):
    firm.send(firm.chain(CLINIC, 4))
    with psycopg.connect(firm.url) as c:
        c.execute("INSERT INTO incidents (id,org_id,title,time_window,alerts,note,source) VALUES ('inc-map',%s,'x','','[]','','submitted')", (firm.boss.org,))
        c.execute("INSERT INTO detections (org_id,environment,data_class,incident_id,signs,opened_at) VALUES (%s,'staging','live','inc-map',%s,now())", (firm.boss.org, ["records|cpu", "records|memory", "reception|errors"]))
    m = firm.look()
    assert m["incidentId"] == "inc-map" and m["by"]["records"]["short"] == "memory full"
    assert m["by"]["reception"]["state"] == "ok"  # failures are measured here, so an old sign says nothing


def test_every_company_and_environment_for_itself(firm):
    firm.send(firm.chain(CLINIC, 4))
    second = firm.connect("shop", "synthetic")
    firm.send(firm.chain([("kiosk", "server", None, {})], 4), "shop", "synthetic", second)
    assert set(firm.look(environment="shop", source="synthetic")["by"]) == {"visitors", "kiosk"}
    assert "kiosk" not in firm.look(environment="staging", source="live")["by"]
    other = person(firm.app, "ben", "Red Garage")
    assert firm.look(other, environment="staging", source="live")["nodes"] == []
    assert join(firm.app, firm.boss, "dev", "developer").get("/api/telemetry/map").status_code == 200
    assert firm.boss.get("/api/telemetry/map", params={"environment": "a\x00"}).status_code == 400
