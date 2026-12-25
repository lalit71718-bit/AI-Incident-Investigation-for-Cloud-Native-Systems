"""PostgreSQL access. Every function takes an open connection from db.connect()."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from psycopg.types.json import Jsonb

FIXTURES = Path(__file__).resolve().parent / "fixtures.json"
ACTOR = "engineer (unauthenticated prototype)"


def save_incident(conn, inc: dict, source: str, ground_truth: dict | None = None, provenance: dict | None = None) -> None:
    conn.execute(
        """INSERT INTO incidents (id,title,time_window,alerts,note,source,ground_truth,provenance,dependencies)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING""",
        (inc["id"], inc["title"], inc["window"], Jsonb(inc["alerts"]), inc.get("note", ""), source, Jsonb(ground_truth) if ground_truth else None, Jsonb(provenance or {}), Jsonb(inc.get("dependencies") or [])),
    )
    with conn.cursor() as cur:  # one batch: a round trip per line would take a minute on a distant database
        cur.executemany(
            "INSERT INTO telemetry_items (incident_id,id,kind,service,ts,text,value,seq) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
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


def list_incidents(conn) -> list[dict]:
    rows = conn.execute("SELECT id,title,time_window,alerts,source FROM incidents ORDER BY source='fixture' DESC, created_at").fetchall()
    return [{"id": r["id"], "title": r["title"], "window": r["time_window"], "alerts": r["alerts"], "source": r["source"]} for r in rows]


def get_incident(conn, incident_id: str) -> dict | None:
    r = conn.execute(
        """SELECT i.*, (SELECT coalesce(json_agg(json_build_object('id',t.id,'kind',t.kind,'service',t.service,'ts',t.ts,'text',t.text,'value',t.value) ORDER BY t.seq), '[]'::json)
                        FROM telemetry_items t WHERE t.incident_id = i.id) AS telemetry
           FROM incidents i WHERE i.id=%s""", (incident_id,)).fetchone()
    if not r:
        return None
    tel = r["telemetry"]
    for t in tel:
        if t["value"] is None:
            del t["value"]
    return {"id": r["id"], "title": r["title"], "window": r["time_window"], "alerts": r["alerts"], "note": r["note"], "source": r["source"], "groundTruth": r["ground_truth"], "dependencies": r["dependencies"], "telemetry": tel}


def save_investigation(conn, incident_id: str, inv: dict) -> str:
    iid = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO investigations (id,incident_id,mode,model,note,redactions,tokens_approx,tokens_in,tokens_out,retries,latency_ms,steps,hypotheses,context,failed,waited_ms,tool_calls,sop)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (iid, incident_id, inv["mode"], inv.get("model"), inv.get("note"), inv["redactions"], inv["tokensApprox"], inv.get("tokensIn"), inv.get("tokensOut"), inv.get("retries", 0), inv["latencyMs"], Jsonb(inv["steps"]), Jsonb(inv["hypotheses"]), Jsonb(inv.get("context", {})), bool(inv.get("failed")), inv.get("waitedMs", 0), inv.get("toolCalls"), Jsonb(inv.get("sop") or [])),
    )
    return iid


def add_audit(conn, incident_id: str | None, action: str, detail: str, hypothesis_index: int | None = None, correction: dict | None = None, actor: str | None = None) -> dict:
    actor = actor or ACTOR
    rid = str(uuid.uuid4())
    r = conn.execute(
        "INSERT INTO audit_log (id,incident_id,action,detail,actor,hypothesis_index,correction) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id,created_at",
        (rid, incident_id, action, detail, actor, hypothesis_index, Jsonb(correction) if correction else None),
    ).fetchone()
    return {"id": str(r["id"]), "at": r["created_at"].isoformat(), "incidentId": incident_id, "action": action, "detail": detail, "actor": actor, "hypothesisIndex": hypothesis_index, "correction": correction}


def add_decision(conn, incident_id: str, action: str, detail: str, hypothesis_index: int | None, correction: dict | None, actor: str | None = None) -> None:
    """Linked to the latest investigation of the incident."""
    conn.execute(
        "INSERT INTO decisions (id,incident_id,investigation_id,action,hypothesis_index,correction,detail,actor) VALUES (%s,%s,(SELECT id FROM investigations WHERE incident_id=%s ORDER BY created_at DESC LIMIT 1),%s,%s,%s,%s,%s)",
        (str(uuid.uuid4()), incident_id, incident_id, action, hypothesis_index, Jsonb(correction) if correction else None, detail, actor or ACTOR),
    )


def audit_for(conn, incident_id: str) -> list[dict]:
    rows = conn.execute("SELECT * FROM audit_log WHERE incident_id=%s ORDER BY created_at, id", (incident_id,)).fetchall()
    return [{"id": str(r["id"]), "at": r["created_at"].isoformat(), "incidentId": r["incident_id"], "action": r["action"], "detail": r["detail"], "actor": r["actor"], "hypothesisIndex": r["hypothesis_index"], "correction": r["correction"]} for r in rows]


def run_stats(conn) -> dict:
    """Aggregate report over all stored investigations: sizes, retries, failures."""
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
           FROM investigations"""
    ).fetchone()
    return {k: int(v) for k, v in r.items()}


def gemini_attempts_today(conn) -> int:
    """Model requests today (UTC): one per run that used or tried the model, two when it was asked to reconsider."""
    r = conn.execute(
        """SELECT coalesce(sum(coalesce((context->>'modelCalls')::int, 1)), 0) AS n FROM investigations
           WHERE created_at >= date_trunc('day', now() AT TIME ZONE 'utc') AT TIME ZONE 'utc'
             AND (mode LIKE 'gemini%%' OR failed)"""
    ).fetchone()
    return int(r["n"])
