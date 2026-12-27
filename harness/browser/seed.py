"""Test data for the browser check of the Workbench: two companies, six roles and incidents with synthetic telemetry. Only for a new, empty test database.
Usage: python harness/browser/seed.py DATABASE_URL API_URL WEB_URL OUT.json"""
import json
import os
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import httpx
import psycopg

for k, v in (("AEGIS_TELEMETRY_MAX_RECORDS", "1000000"), ("AEGIS_TELEMETRY_MAX_MB", "2000"), ("AEGIS_TELEMETRY_TOTAL_MB", "4000")):  # several incidents at once are more than the normal limit
    os.environ.setdefault(k, v)
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend" / "tests")]
from telemetry_data import log, metric, moment, put, span  # noqa: E402
import test_intelligence_known as known  # noqa: E402

DB, API, WEB, OUT = sys.argv[1:5]
PASSWORD, S, SESSIONS = "browser-check-9!", timedelta(seconds=1), {}
with psycopg.connect(DB) as c:
    assert c.execute("SELECT count(*) FROM users").fetchone()[0] == 0, "not an empty test database"


class Person(httpx.Client):
    count = 0

    def __init__(self, name):
        Person.count += 1  # seven different visitors, as in real life; the sign-up limit counts per address
        super().__init__(base_url=API, headers={"origin": WEB, "x-forwarded-for": f"10.0.0.{Person.count}"}, timeout=60, trust_env=False)
        SESSIONS[name] = self
        self.email = f"{name}@example.com"
        self.call("/api/auth/signup", {"name": name, "email": self.email, "password": PASSWORD})

    def call(self, url, body):
        r = self.post(url, json=body)
        assert r.status_code < 300, (url, r.status_code, r.text[:300])
        return r.json()

    def report(self, title, start, seconds, environment="staging", run=True, **more):
        iid = self.call("/api/incidents", {"title": title, "alerts": "shop: customers report a problem", "telemetryScope": {"start": start.isoformat(), "end": (start + seconds * S).isoformat(), "environment": environment, "source": "synthetic"}, **more})["incident"]["id"]
        if run:
            self.call("/api/investigate", {"incidentId": iid})
        with psycopg.connect(DB) as conn:  # the hourly limit has its own tests
            conn.execute("DELETE FROM run_quota")
        return iid


owner, rival = Person("owner"), Person("rival")
org = owner.call("/api/orgs", {"name": "Acme Shop"})["org"]["id"]
other = rival.call("/api/orgs", {"name": "Rival Ltd"})["org"]["id"]
for role in ("admin", "manager", "sre", "developer", "auditor"):
    token = owner.call("/api/orgs/invitations", {"email": f"{role}@example.com", "role": role})["token"]
    Person(role).call("/api/invitations/accept", {"token": token})


def store(db, connection, scenario, start, environment="staging"):
    draw, known.render = known.render, lambda s, ns, _: draw(s, ns, environment)
    known.store(db, connection, known.KNOWN[scenario], start)
    known.render = draw


link = lambda p, env: p.call("/api/telemetry/connections", {"name": f"{env} shop", "environment": env, "source": "synthetic"})
staging, partial, demo, theirs = link(owner, "staging"), link(owner, "partial"), link(owner, "demo"), link(rival, "staging")
at = {n: moment(m) for n, m in (("S03", 60), ("S10", 130), ("S05", 200), ("S06b", 260), ("S01", 320), ("late", 400), ("early", 520))}
for n in ("S03", "S10", "S05", "S06b", "S01"):
    store(DB, staging, n, at[n])
store(DB, theirs, "S03", at["S03"])
store(DB, partial, "S03", at["S03"], "partial")
with psycopg.connect(DB) as c:  # a service without metrics in the incident, and requests that lost their middle step
    c.execute("DELETE FROM telemetry_records WHERE environment='partial' AND kind='metric' AND service='order-service' AND ts >= %s", (at["S03"],))
    c.execute("DELETE FROM telemetry_records WHERE environment='partial' AND kind='span' AND service='order-service' AND ts >= %s AND ('x' || substr(trace_id, 1, 2))::bit(8)::int %% 3 = 0", (at["S03"],))


def shop(start, broken, base):
    """gate > order > payment: payment fails, or it is only slow. The same error lines both times."""
    rows = []
    for i in range(300):
        hit, t = i >= 200, start - 25 * 60 * S + i * 4 * S if i < 200 else start + (i - 200) * 4 * S
        for k, s in enumerate(("gate", "order", "payment")):
            rows.append(span(s, t + timedelta(milliseconds=k), base + i, (base + i) * 3 + k + 1, (base + i) * 3 + k if k else None, ms=(900.0 if hit and not broken else 20.0) - k, code=500 if hit and broken else 200))
    rows += [log("payment", start + i * 10 * S, f"card service did not answer order {i}") for i in range(30)]
    return rows + [metric(s, start + i * 15 * S, "up", 1) for s in ("gate", "order", "payment") for i in range(-90, 40)]


put(DB, org, demo["id"], shop(at["early"], True, 10_000) + shop(at["late"], False, 20_000), environment="demo")
ids = {
    "again": owner.report("Checkout errors, reported by support", at["S03"] + 20 * S, 280, severity="high"),
    "twin": owner.report("Checkout errors, alert of the monitoring", at["S03"], 300),
    "shared": owner.report("Payment errors two hours ago", at["S10"], 720, severity="critical"),
    "database": owner.report("Stock pages fail", at["S05"], 300),
    "memory": owner.report("Memory alert of the order service", at["S06b"], 300, severity="low"),
    "healthy": owner.report("False alarm", at["S01"], 300, severity="low"),
    "partial": owner.report("Payment errors, telemetry incomplete", at["S03"], 300, environment="partial"),
    "early": owner.report("Demo shop: payment fails", at["early"], 600, environment="demo"),
    "late": owner.report("Demo shop: payment is slow", at["late"], 600, environment="demo"),
    "theirs": rival.report("RIVAL-SECRET outage", at["S03"], 300),
    "pasted": owner.call("/api/incidents", {"title": "Pasted text", "alerts": "cart: slow", "telemetryText": "10:02:14 [log] cart: ERROR timeout\n10:02:15 [span] cart: Call = 2900"})["incident"]["id"],
}
rival_run = rival.get(f"/api/incidents/{ids['theirs']}/runs").json()["runs"][0]["id"]
Path(OUT).write_text(json.dumps({"password": PASSWORD, "ids": ids, "org": org, "other": other, "rivalRun": rival_run, "sessions": {n: p.cookies["aegis_session"] for n, p in SESSIONS.items()}, "start": at["S03"].isoformat(), "end": (at["S03"] + 300 * S).isoformat()}))
print("seeded", ids)
