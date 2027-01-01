"""Helpers for the investigation tests: exact telemetry, written straight to the database so that every time is known."""
import uuid
from datetime import datetime, timedelta, timezone

import psycopg
from psycopg.types.json import Jsonb


def moment(minutes_ago=0.0):
    return datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=minutes_ago)


def put(url, org, connection, records, environment="staging", source="synthetic"):
    """records: dicts with kind, service, ts and any other column. Metrics also take type and unit. Returns the ids."""
    ids = []
    with psycopg.connect(url) as conn:
        for r in records:
            r = {"received_at": moment(), "name": "", "body": "", "attributes": {}, "issues": []} | r
            type_, unit = r.pop("type", "gauge"), r.pop("unit", "")
            if r["kind"] == "metric":
                r.setdefault("series", f"{r['service']}|{r['name']}|{sorted(r['attributes'].items())}")
                conn.execute("INSERT INTO telemetry_series (connection_id,series,org_id,service,name,type,unit,labels) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                             (connection, r["series"], org, r["service"], r["name"], type_, unit, Jsonb(r["attributes"])))
            conn.execute("INSERT INTO telemetry_sources (connection_id,service,kind,org_id) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING", (connection, r["service"], r["kind"], org))
            r = {k: Jsonb(v) if k in ("attributes", "detail") else v for k, v in r.items()}
            cols = list(r)
            ids.append(conn.execute(f"INSERT INTO telemetry_records (org_id,connection_id,environment,data_class,resource,raw,fingerprint,{','.join(cols)}) VALUES (%s,%s,%s,%s,'{{}}','{{\"secret_raw\": 1}}',%s,{','.join(['%s'] * len(cols))}) RETURNING id",
                                    (org, connection, environment, source, uuid.uuid4(), *r.values())).fetchone()[0])
    return ids


def log(service, ts, text="boom 17", severity="ERROR", **k):
    return {"kind": "log", "service": service, "ts": ts, "body": text, "severity": severity} | k


def metric(service, ts, name, value, type_="gauge", unit="", detail=None, **labels):
    return {"kind": "metric", "service": service, "ts": ts, "name": name, "value": value, "type": type_, "unit": unit, "attributes": labels} | ({"detail": detail} if detail else {})


def span(service, ts, trace, sid, parent=None, ms=100.0, kind="server", code=None, status="unset", name="GET /orders", **attributes):
    return {"kind": "span", "service": service, "ts": ts, "trace_id": f"{trace:032x}", "span_id": f"{sid:016x}", "parent_span_id": f"{parent:016x}" if parent else None, "duration_ms": ms, "status": status, "name": name,
            "attributes": {"span.kind": kind} | ({"http.status_code": str(code)} if code else {}) | {k.replace("__", "."): v for k, v in attributes.items()}}


def report(c, start, end=None, environment="staging", source="synthetic", **more):
    """A new incident with a telemetry scope, over the API."""
    return c.post("/api/incidents", json={"title": "orders fail", "alerts": "orders: errors", "telemetryScope": {"start": start.isoformat(), "end": end.isoformat() if end else None, "environment": environment, "source": source} | more})


def reported(c, start, end=None, **k):
    r = report(c, start, end, **k)
    assert r.status_code == 200, r.text
    return r.json()["incident"]["id"]


def run(c, iid):
    return c.post("/api/investigate", json={"incidentId": iid})
