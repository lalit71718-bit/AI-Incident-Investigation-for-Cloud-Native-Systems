"""PostgreSQL access. Every function takes an open connection from db.connect().

Functions that read or write a company's records take its org_id as a required argument. The built-in samples (fixture, collected)
have no company and can be read by all, but runs, decisions and audit entries about them belong to the company that made them."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from psycopg.types.json import Jsonb

FIXTURES = Path(__file__).resolve().parent / "fixtures.json"
ACTOR = "engineer (unauthenticated prototype)"


def save_incident(conn, inc: dict, source: str, ground_truth: dict | None = None, provenance: dict | None = None, *, org_id: str | None = None, scope: dict | None = None) -> None:
    # A sample may be inserted twice when two servers start together. For a company's incident a clash must fail, never merge.
    clash = "" if org_id else "ON CONFLICT DO NOTHING"
    conn.execute(
        f"""INSERT INTO incidents (id,title,time_window,alerts,note,source,ground_truth,provenance,dependencies,org_id)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) {clash}""",
        (inc["id"], inc["title"], inc["window"], Jsonb(inc["alerts"]), inc.get("note", ""), source, Jsonb(ground_truth) if ground_truth else None, Jsonb(provenance or {}), Jsonb(inc.get("dependencies") or []), org_id),
    )
    if scope:
        conn.execute("UPDATE incidents SET started_at=%s, ended_at=%s, environment=%s, data_class=%s WHERE id=%s AND org_id=%s", (scope["startedAt"], scope["endedAt"], scope["environment"], scope["source"], inc["id"], org_id))
    with conn.cursor() as cur:  # one batch: a round trip per line would take a minute on a distant database
        cur.executemany(
            f"INSERT INTO telemetry_items (incident_id,id,kind,service,ts,text,value,seq) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) {clash}",
            [(inc["id"], t["id"], t["kind"], t["service"], t["ts"], t["text"], t.get("value"), n) for n, t in enumerate(inc["telemetry"])],
        )


def seed_fixtures(conn) -> int:
    n = 0
    for inc in json.loads(FIXTURES.read_text(encoding="utf8")):
        before = conn.execute("SELECT 1 FROM incidents WHERE id=%s", (inc["id"],)).fetchone()
        if not before:
            save_incident(conn, inc, "fixture", provenance={"origin": "synthetic fixture modelled on the Online Boutique checkout path; not real cluster output"})
            n += 1
        else:  # a database seeded before service calls were recorded
            conn.execute("UPDATE incidents SET dependencies=%s WHERE id=%s AND source='fixture'", (Jsonb(inc.get("dependencies") or []), inc["id"]))
    return n


def import_collected(conn, directory: Path) -> int:
    """Imports harness/collect.mjs output (data/incidents/*.json, not submitted-*). Team-generated telemetry only."""
    n = 0
    if not directory.exists():
        return 0
    for f in sorted(directory.glob("*.json")):
        if f.name.startswith("submitted-"):
            continue
        try:
            inc = json.loads(f.read_text(encoding="utf8"))
            if not (inc.get("id") and isinstance(inc.get("telemetry"), list) and isinstance(inc.get("alerts"), list)):
                continue
        except (OSError, ValueError):
            continue
        if conn.execute("SELECT 1 FROM incidents WHERE id=%s", (inc["id"],)).fetchone():
            continue
        save_incident(conn, inc, "collected", inc.get("groundTruth"), {"origin": "team-run OpenTelemetry Demo via harness/collect.mjs", "file": f.name, **(inc.get("provenance") or {})})
        n += 1
    return n


def _scope(r: dict) -> dict | None:
    """Which stored telemetry belongs to the incident. None: it holds pasted text, or it is a sample."""
    return {"startedAt": r["started_at"], "endedAt": r["ended_at"], "environment": r["environment"], "source": r["data_class"]} if r["started_at"] else None


def scope_json(s: dict) -> dict:
    return {"start": s["startedAt"].isoformat(), "end": s["endedAt"].isoformat() if s["endedAt"] else None, "environment": s["environment"], "source": s["source"]}


def list_incidents(conn, org_id: str | None) -> list[dict]:
    """The company's incidents, newest first, then the samples. org_id None: samples only."""
    rows = conn.execute(
        """SELECT i.id,i.title,i.time_window,i.alerts,i.source,i.started_at,i.ended_at,i.environment,i.data_class,i.created_at,i.org_id,i.provenance->>'severity' AS severity,a.who,a.at AS ack_at
           FROM incidents i LEFT JOIN incident_acks a ON a.incident_id=i.id
           WHERE i.org_id=%s OR i.org_id IS NULL
           ORDER BY i.org_id IS NULL, CASE WHEN i.org_id IS NOT NULL THEN i.created_at END DESC, i.source='fixture' DESC, i.created_at""", (org_id,)).fetchall()
    return [{"id": r["id"], "title": r["title"], "window": r["time_window"], "alerts": r["alerts"], "source": r["source"]} | ({"createdAt": r["created_at"].isoformat(), "severity": r["severity"], "ack": {"by": r["who"], "at": r["ack_at"].isoformat()} if r["who"] else None} if r["org_id"] else {}) | ({"scope": scope_json(s)} if (s := _scope(r)) else {}) for r in rows]


def get_incident(conn, org_id: str | None, incident_id: str) -> dict | None:
    """None both for an unknown incident and for one of another company, so that nobody learns that it exists."""
    if "\x00" in incident_id:  # PostgreSQL cannot even look for it
        return None
    r = conn.execute(
        """SELECT i.*, (SELECT coalesce(json_agg(json_build_object('id',t.id,'kind',t.kind,'service',t.service,'ts',t.ts,'text',t.text,'value',t.value) ORDER BY t.seq), '[]'::json)
                        FROM telemetry_items t WHERE t.incident_id = i.id) AS telemetry
           FROM incidents i WHERE i.id=%s AND (i.org_id=%s OR i.org_id IS NULL)""", (incident_id, org_id)).fetchone()
    if not r:
        return None
    tel = r["telemetry"]
    for t in tel:
        if t["value"] is None:
            del t["value"]
    return {"id": r["id"], "title": r["title"], "window": r["time_window"], "alerts": r["alerts"], "note": r["note"], "source": r["source"], "groundTruth": r["ground_truth"], "dependencies": r["dependencies"], "telemetry": tel, "scope": (scope := _scope(r))} | ({"createdAt": r["created_at"]} if scope else {})


def save_investigation(conn, org_id: str, incident_id: str, inv: dict) -> str:
    iid = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO investigations (id,incident_id,mode,model,note,redactions,tokens_approx,tokens_in,tokens_out,retries,latency_ms,steps,hypotheses,context,failed,waited_ms,tool_calls,sop,org_id)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (iid, incident_id, inv["mode"], inv.get("model"), inv.get("note"), inv["redactions"], inv["tokensApprox"], inv.get("tokensIn"), inv.get("tokensOut"), inv.get("retries", 0), inv["latencyMs"], Jsonb(inv["steps"]), Jsonb(inv["hypotheses"]), Jsonb(inv.get("context", {})), bool(inv.get("failed")), inv.get("waitedMs", 0), inv.get("toolCalls"), Jsonb(inv.get("sop") or []), org_id),
    )
    return iid


def _run(r: dict) -> dict:
    return {"id": str(r["id"]), "at": r["created_at"].isoformat(), "mode": r["mode"], "model": r["model"], "note": r["note"], "failed": r["failed"], "latencyMs": r["latency_ms"], "diagnoses": len(r["hypotheses"]), "outcome": (r["context"] or {}).get("outcome"),
            "engine": r["engine"], "snapshotBytes": r["bytes"], "snapshotSha256": r["sha256"]}


_RUNS = """SELECT v.*, s.engine, s.bytes, s.sha256 FROM investigations v LEFT JOIN investigation_snapshots s ON s.investigation_id=v.id AND s.org_id=v.org_id
           WHERE v.org_id=%s AND v.incident_id=%s"""


def runs_of(conn, org_id: str, incident_id: str) -> list[dict]:
    """The company's newest runs of an incident."""
    return [_run(r) for r in conn.execute(f"{_RUNS} ORDER BY v.created_at DESC, v.id LIMIT 100", (org_id, incident_id)).fetchall()]


def run_of(conn, org_id: str, incident_id: str, run_id: str) -> dict | None:
    r = conn.execute(f"{_RUNS} AND v.id=%s", (org_id, incident_id, run_id)).fetchone()
    if not r:
        return None
    made = conn.execute("SELECT action,hypothesis_index,correction,detail,actor,created_at FROM decisions WHERE org_id=%s AND incident_id=%s AND investigation_id=%s ORDER BY created_at,id", (org_id, incident_id, run_id)).fetchall()
    return _run(r) | {"steps": r["steps"], "hypotheses": r["hypotheses"], "context": r["context"],
                      "decisions": [{"at": d["created_at"].isoformat(), "action": d["action"], "detail": d["detail"], "actor": d["actor"], "hypothesisIndex": d["hypothesis_index"], "correction": d["correction"]} for d in made]}


def latest_findings(conn, org_id: str, incident_id: str) -> tuple[list[dict], list[dict], str] | None:
    """The named causes and the observed faults of the newest investigation, and its id. None: there was no investigation yet."""
    r = conn.execute("SELECT id, hypotheses, context->'observed' AS observed FROM investigations WHERE org_id=%s AND incident_id=%s ORDER BY created_at DESC LIMIT 1", (org_id, incident_id)).fetchone()
    return (r["hypotheses"] or [], r["observed"] or [], str(r["id"])) if r else None


def add_audit(conn, org_id: str | None, incident_id: str | None, action: str, detail: str, hypothesis_index: int | None = None, correction: dict | None = None, actor: str | None = None) -> dict:
    actor = actor or ACTOR
    rid = str(uuid.uuid4())
    r = conn.execute(
        "INSERT INTO audit_log (id,incident_id,action,detail,actor,hypothesis_index,correction,org_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id,created_at",
        (rid, incident_id, action, detail, actor, hypothesis_index, Jsonb(correction) if correction else None, org_id),
    ).fetchone()
    return {"id": str(r["id"]), "at": r["created_at"].isoformat(), "incidentId": incident_id, "action": action, "detail": detail, "actor": actor, "hypothesisIndex": hypothesis_index, "correction": correction}


def add_decision(conn, org_id: str, incident_id: str, action: str, detail: str, hypothesis_index: int | None, correction: dict | None, actor: str | None = None, investigation_id: str | None = None) -> None:
    """Linked to the investigation that was checked before, or to the latest one of the incident."""
    conn.execute(
        "INSERT INTO decisions (id,incident_id,investigation_id,action,hypothesis_index,correction,detail,actor,org_id) VALUES (%s,%s,coalesce(%s::uuid, (SELECT id FROM investigations WHERE org_id=%s AND incident_id=%s ORDER BY created_at DESC LIMIT 1)),%s,%s,%s,%s,%s,%s)",
        (str(uuid.uuid4()), incident_id, investigation_id, org_id, incident_id, action, hypothesis_index, Jsonb(correction) if correction else None, detail, actor or ACTOR, org_id),
    )


def audit_for(conn, org_id: str, incident_id: str) -> list[dict]:
    rows = conn.execute("SELECT * FROM audit_log WHERE org_id=%s AND incident_id=%s ORDER BY created_at, id", (org_id, incident_id)).fetchall()
    return [{"id": str(r["id"]), "at": r["created_at"].isoformat(), "incidentId": r["incident_id"], "action": r["action"], "detail": r["detail"], "actor": r["actor"], "hypothesisIndex": r["hypothesis_index"], "correction": r["correction"]} for r in rows]


def run_stats(conn, org_id: str) -> dict:
    """Aggregate report over the company's stored investigations: sizes, retries, failures."""
    r = conn.execute(
        """SELECT count(*) AS runs,
                  count(*) FILTER (WHERE mode LIKE 'gemini%%') AS model_runs,
                  count(*) FILTER (WHERE failed) AS failed_runs,
                  coalesce(sum(retries),0) AS retries,
                  coalesce(round(avg(tokens_approx)),0) AS avg_tokens_sent,
                  coalesce(round(avg((context->>'itemsIn')::numeric)),0) AS avg_items_in,
                  coalesce(round(avg((context->>'itemsSent')::numeric)),0) AS avg_items_sent,
                  coalesce(max((context->>'itemsIn')::int),0) AS max_items_in,
                  coalesce(sum(redactions),0) AS redacted_items
           FROM investigations WHERE org_id=%s""", (org_id,)
    ).fetchone()
    return {k: int(v) for k, v in r.items()}


def gemini_attempts_today(conn) -> int:
    """Model requests today (UTC) by ALL companies, because they share one Gemini key: one per run that used or tried the model, two when it was asked to reconsider,
    and every request for a second opinion, repeated ones included."""
    r = conn.execute(
        """WITH today AS (SELECT date_trunc('day', now() AT TIME ZONE 'utc') AT TIME ZONE 'utc' AS began)
           SELECT (SELECT coalesce(sum(coalesce((context->>'modelCalls')::int, 1)), 0) FROM investigations, today WHERE created_at >= began AND (mode LIKE 'gemini%%' OR failed))
                + (SELECT coalesce(sum(model_calls), 0) FROM gemini_opinions, today WHERE created_at >= began) AS n"""
    ).fetchone()
    return int(r["n"])
