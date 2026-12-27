"""Do two incidents belong together? Fixed rules on the saved evidence of their newest runs. Section 7 of docs/STAGE_2_2_DESIGN.md.

compare() is a plain calculation. The rest keeps the suggestions: AEGIS suggests, a person accepts or rejects. Nothing here reads telemetry, changes an
incident, a run or a snapshot, or merges anything. Likeness is never a proof of a shared cause."""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta

from psycopg.types.json import Jsonb

from .. import repo
from .errors import RunError
from .settings import RELATED as R, RELATED_SHA, SCORING

DUPLICATE, SHARED, SIMILAR, UNRELATED = "duplicate", "shared cause", "similar", "unrelated"
MEANING = {
    DUPLICATE: "Probably the same event, reported twice.",
    SHARED: "Separate incidents with the same suspected cause. This is no proof that the cause is really the same.",
    SIMILAR: "Separate incidents that look alike in the same service. Their suspected causes differ.",
    UNRELATED: "The saved evidence does not connect them. This is no proof that they have nothing to do with each other.",
}
NOTE = "Likeness points are not a probability, and likeness is no proof of a shared cause. Only a person can decide."
ORDER = {SIMILAR: 0, SHARED: 1, DUPLICATE: 2}
LINKS_LOCK = 22_011
ACTOR = "AEGIS (fixed rules)"


# ---------- the comparison ----------

def why_not(p: dict | None) -> str | None:
    """Why an incident cannot be compared. None: it can."""
    if p is None:
        return "It has no time window and environment, so it cannot be compared."
    if p["evidence"] is None:
        return "It has no saved telemetry investigation yet."
    if not p["ok"]:
        return "The checksum of its saved evidence is wrong."
    if p["review"] in ("reject", "correct"):
        return f"A person {'rejected' if p['review'] == 'reject' else 'corrected'} the diagnosis of its newest investigation."
    if not p["evidence"]["causes"]:
        return "Its newest investigation named no suspected cause."
    return None


def compare(a: dict, b: dict) -> dict:
    """The relation of two incidents, with everything that is the same or different and the saved items that show it. The order does not matter:
    a and b are put in the order of their ids."""
    if a["id"] > b["id"]:
        a, b = b, a
    pair = {"a": a["id"], "b": b["id"], "comparable": False, "relation": None, "points": 0, "same": [], "different": []}
    if whys := [f"{p['id']}: {w}" for p in (a, b) if (w := why_not(p))]:
        return pair | {"why": whys}
    if (a["environment"], a["source"]) != (b["environment"], b["source"]):
        return pair | {"why": ["Incidents of different environments or kinds of data are never compared."]}
    if abs(a["start"] - b["start"]) > timedelta(days=R["days"]):
        return pair | {"why": [f"They began more than {R['days']} days apart."]}
    found = [_pair(a, b, x, y) for x in a["evidence"]["causes"] for y in b["evidence"]["causes"]]
    best = max(found, key=lambda f: (ORDER.get(f["relation"], -1), f["points"], f["cause"]["service"], f["cause"]["failures"]))
    rest = [sorted({f"{c['service']} ({c['failure']})" for c in p["evidence"]["causes"]} - {f"{best['cause']['services'][i]} ({best['cause']['failures'][i]})"}) for i, p in enumerate((a, b))]
    for p, more in zip((a, b), rest):
        if more:
            best["different"].append({"text": f"{p['id']} has further suspected causes: {', '.join(more[:5])}", "evidence": {}})
    return pair | {"comparable": True, "why": [], "meaning": MEANING[best["relation"]], "note": NOTE, "rules": {"version": R["version"], "sha256": RELATED_SHA}} | best


def _pair(a: dict, b: dict, x: dict, y: dict) -> dict:
    parts, same, different = dict.fromkeys(("service", "failure", "patterns", "affected"), 0), [], []

    def say(ok: bool, text: str, left, right, part: str | None = None, points: float = 0) -> None:
        if part:
            parts[part] = round(points)
        (same if ok else different).append({"text": text, "evidence": {a["id"]: list(left)[:6], b["id"]: list(right)[:6]}} | ({"part": part, "points": round(points)} if part and points else {}))

    cause = (x["evidence"], y["evidence"])
    one = x["service"] == y["service"]
    kind = x["failure"] == y["failure"]
    say(one, f"The same suspected service: {x['service']}" if one else f"Different suspected services: {x['service']} and {y['service']}", *cause, "service", R["service"] * one)
    say(kind, f"The same kind of failure: {x['failure']}" if kind else f"Different kinds of failure: {x['failure']} and {y['failure']}", *cause, "failure", R["failure"] * kind)

    logs = (_new_lines(a, x["service"]), _new_lines(b, y["service"])) if one else ({}, {})
    both, every = sorted(logs[0].keys() & logs[1].keys()), logs[0].keys() | logs[1].keys()
    if both:
        say(True, f"{len(both)} of {len(every)} error patterns of {x['service']} are the same: " + ", ".join(f'"{t[:120]}" ({logs[0][t]["count"]} and {logs[1][t]["count"]} lines)' for t in both[:3]),
            [logs[0][t]["id"] for t in both], [logs[1][t]["id"] for t in both], "patterns", R["patterns"] * len(both) / len(every))
    elif every:
        say(False, f"No error pattern of {x['service']} is the same", [v["id"] for v in logs[0].values()], [v["id"] for v in logs[1].values()])

    hit = [{i["service"]: i["evidence"] for i in c["impact"] if i["label"] in ("direct", "indirect")} for c in (x, y)]
    shared, all_ = sorted(hit[0].keys() & hit[1].keys()), sorted(hit[0].keys() | hit[1].keys())
    pick = lambda n, names: [i for s in names for i in hit[n].get(s, ())[:2]]
    if shared:
        say(True, f"{len(shared)} of {len(all_)} affected services are the same: {', '.join(shared[:5])}", pick(0, shared), pick(1, shared), "affected", R["affected"] * len(shared) / len(all_))
    if len(shared) < len(all_):
        only = [s for s in all_ if s not in shared]
        say(False, f"Affected in only one of them: {', '.join(only[:5])}", pick(0, only), pick(1, only))

    start, end = max(a["start"], b["start"]), min(a["end"], b["end"])
    over = max(timedelta(0), end - start) / min(a["end"] - a["start"], b["end"] - b["start"])
    say(over >= R["overlap"], f"Their time windows overlap by {_percent(over)} of the shorter one" if over else f"Their time windows do not overlap; they began {_apart(abs(a['start'] - b['start']))} apart", ["I1"], ["I1"])

    points, relation = sum(parts.values()), UNRELATED
    if one and kind:
        relation = SHARED
        if over >= R["overlap"] and (proof := _proof(a, b, x["service"], logs, both, start, end)):
            say(True, *proof)
            relation = DUPLICATE
        elif over >= R["overlap"]:
            different.append({"text": "No shared failed or slow request and no shared error pattern was found in the common time, so they are not called duplicates", "evidence": {}})
    elif points >= R["minimum"]:
        relation = SIMILAR
    return {"relation": relation, "kind": DUPLICATE if relation == DUPLICATE else None if relation == UNRELATED else SIMILAR, "points": points, "parts": parts, "same": same, "different": different,
            "cause": {"service": x["service"] if one else f"{x['service']}, {y['service']}", "services": [x["service"], y["service"]], "failures": [x["failure"], y["failure"]], "confidence": [x["confidence"], y["confidence"]]}}


def _new_lines(p: dict, service: str) -> dict[str, dict]:
    """Error patterns of a service in the incident that are new or clearly more frequent than before. Usual noise connects nothing."""
    e, by = p["evidence"], defaultdict(dict)
    for r in e["logs"]:
        if r["service"] == service:
            by[r["pattern"]][r["window"]] = r
    share = (p["end"] - p["start"]) / (_at(e["earlier"]["end"]) - _at(e["earlier"]["start"]))
    return {t: w["incident"] for t, w in by.items() if "incident" in w and ("earlier" not in w or w["incident"]["count"] >= SCORING["log_times"] * share * w["earlier"]["count"])}


def _proof(a: dict, b: dict, service: str, logs, both: list[str], start: datetime, end: datetime) -> tuple | None:
    """The same event: one failed or slow request, or one error line, that lies in both time windows."""
    mine = []
    for p in (a, b):
        times = {t["traceId"]: t for t in p["evidence"]["traces"]}
        mine.append({t: (r["id"], times.get(t)) for r in p["evidence"]["patterns"] if service in (*r["origins"], *r["slowBy"]) for t in r["examples"]})
    if one := sorted(mine[0].keys() & mine[1].keys()):
        return f"The same failed or slow request is saved in both: trace {one[0]}" + (f" and {len(one) - 1} more" if len(one) > 1 else ""), [mine[0][t][0] for t in one], [mine[1][t][0] for t in one]
    # Only a few examples of many requests are saved. Both runs read the same stored telemetry, so one that lies in both windows was seen by both.
    for n, other in ((0, b), (1, a)):
        for t, (item, saved) in sorted(mine[n].items()):
            if saved and start <= _at(saved["time"]) < end and _at(other["evidence"]["readAt"]) >= _at(saved["time"]) + timedelta(seconds=R["arrival_s"]) and mine[1 - n]:
                cited = [saved["id"], item], sorted({i for i, _ in mine[1 - n].values()})
                return f"A failed or slow request of {service} lies in both time windows: trace {t} at {_at(saved['time']):%H:%M:%S} UTC", *(cited if n == 0 else cited[::-1])
    for t in both:
        rows = logs[0][t], logs[1][t]
        if any(start <= _at(r[k]) < end for r in rows for k in ("first", "last")):
            return f'The same error pattern appears in the common time: "{t[:120]}"', [rows[0]["id"]], [rows[1]["id"]]
    return None


def _at(x: str) -> datetime:
    return datetime.fromisoformat(x)


def _percent(x: float) -> str:
    return "less than 1%" if 0 < x < 0.01 else f"{int(x * 100)}%"


def _apart(d: timedelta) -> str:
    m = int(d.total_seconds() // 60)
    return f"{d.days} day(s)" if d.days else f"{m // 60} hour(s)" if m >= 60 else f"{m} minute(s)"


# ---------- reading saved evidence ----------

# One statement for the incident itself and all it is compared with. The database takes the few needed parts out of each snapshot, so that megabytes of
# evidence do not travel. Every table is restricted to the company by itself.
_PROFILES = f"""
WITH me AS MATERIALIZED (SELECT id, environment, data_class, started_at FROM incidents WHERE id=%(id)s AND org_id=%(org)s AND started_at IS NOT NULL),
linked AS MATERIALIZED (SELECT CASE WHEN incident_a=%(id)s THEN incident_b ELSE incident_a END AS id FROM incident_links WHERE org_id=%(org)s AND %(id)s IN (incident_a, incident_b) AND state='suggested'),
newest AS MATERIALIZED (SELECT i.id FROM incidents i, me WHERE i.org_id=%(org)s AND i.id<>me.id AND i.environment=me.environment AND i.data_class=me.data_class
                          AND i.started_at BETWEEN me.started_at - make_interval(days => {R['days']}) AND me.started_at + make_interval(days => {R['days']}) ORDER BY i.created_at DESC, i.id LIMIT {R['compared']}),
wanted AS MATERIALIZED (SELECT id FROM me UNION SELECT id FROM linked WHERE %(only)s::text IS NULL UNION SELECT id FROM newest WHERE %(only)s::text IS NULL UNION SELECT id FROM incidents WHERE id=%(only)s AND org_id=%(org)s AND started_at IS NOT NULL),
runs AS MATERIALIZED (
  SELECT i.id, i.title, i.environment, i.data_class, v.id AS run, v.hypotheses, l.id IS NOT NULL AS linked,
         (SELECT d.action FROM decisions d WHERE d.org_id=%(org)s AND d.incident_id=i.id AND d.investigation_id=v.id AND d.action IN ('confirm','reject','correct') ORDER BY d.created_at DESC, d.id LIMIT 1) AS review
  FROM wanted w JOIN incidents i ON i.id=w.id AND i.org_id=%(org)s LEFT JOIN linked l ON l.id=i.id
  LEFT JOIN LATERAL (SELECT id, hypotheses FROM investigations WHERE org_id=%(org)s AND incident_id=i.id ORDER BY created_at DESC LIMIT 1) v ON true),
mine AS MATERIALIZED (SELECT coalesce(array_agg(h->>'service'), '{{}}') AS services FROM runs, jsonb_array_elements(hypotheses) h WHERE id=%(id)s)
SELECT r.id, r.title, r.environment, r.data_class, r.run::text AS run, r.review, s.sha256 = encode(sha256(convert_to(s.content, 'UTF8')), 'hex') AS ok, x.evidence
FROM runs r CROSS JOIN mine
LEFT JOIN investigation_snapshots s ON s.investigation_id=r.run AND s.incident_id=r.id AND s.org_id=%(org)s
LEFT JOIN LATERAL (
  SELECT jsonb_build_object('window', j#>'{{scope,windows,incident}}', 'earlier', j#>'{{scope,windows,earlier}}', 'readAt', j#>'{{scope,readAt}}',
    'causes', jsonb_path_query_array(j, '$.result.analysis.problems[*].causes[*]'),
    'logs', (SELECT coalesce(jsonb_agg(e - 'ref' - 'example'), '[]') FROM jsonb_array_elements(j->'logPatterns') e WHERE e->>'window' IN ('incident','earlier') AND e->>'service' = ANY(mine.services)),
    'patterns', (SELECT coalesce(jsonb_agg(e - 'shares' - 'sha256'), '[]') FROM jsonb_array_elements(j->'tracePatterns') e WHERE e->'origins' ?| mine.services OR e->'slowBy' ?| mine.services),
    'traces', (SELECT coalesce(jsonb_agg(jsonb_build_object('id', e->'id', 'traceId', e->'traceId', 'time', e->'time')), '[]') FROM jsonb_array_elements(j->'evidence') e WHERE e->>'kind'='trace' AND e ? 'time')) AS evidence
  FROM (SELECT s.content::jsonb AS j OFFSET 0) c WHERE s.content IS NOT NULL) x ON true
WHERE r.id=%(id)s OR r.linked OR %(only)s::text IS NOT NULL OR EXISTS (SELECT 1 FROM jsonb_array_elements(r.hypotheses) h WHERE h->>'service' = ANY(mine.services))"""


def _profile(r: dict) -> dict:
    e = r["evidence"]
    return {"id": r["id"], "title": r["title"], "environment": r["environment"], "source": r["data_class"], "run": r["run"], "review": r["review"], "ok": r["ok"], "evidence": e} | ({"start": _at(e["window"]["start"]), "end": _at(e["window"]["end"])} if e else {})


def _read(conn, org: str, incident_id: str, only: str | None = None):
    return conn.execute(_PROFILES, {"org": org, "id": incident_id, "only": only})


def look(conn, org: str, incident_id: str, other: str) -> dict:
    """Two incidents of the company, compared now. Nothing is saved."""
    got = {r["id"]: _profile(r) for r in _read(conn, org, incident_id, other).fetchall()}
    if whys := [f"{i}: {why_not(None)}" for i in sorted((incident_id, other)) if i not in got]:
        a, b = sorted((incident_id, other))
        return {"a": a, "b": b, "comparable": False, "relation": None, "points": 0, "same": [], "different": [], "why": whys}
    return compare(got[incident_id], got[other]) | {"investigations": {i: p["run"] for i, p in got.items()}}


# ---------- suggestions ----------

def _lock(conn, org: str) -> None:
    """One change at a time in a company, on all servers together: two runs or two people never decide on old data."""
    conn.execute("SET LOCAL lock_timeout = '10s'")
    conn.execute("SELECT pg_advisory_xact_lock(%s, hashtext(%s))", (LINKS_LOCK, org))


def _basis(c: dict) -> dict:
    return {"relation": c["relation"], "points": c["points"], "service": c["cause"]["service"], "failures": c["cause"]["failures"]}


def new_evidence(c: dict, rejections: list[dict]) -> bool:
    """Is it clearly more than everything that a person rejected for this pair? A repeated run is not."""
    x = _basis(c)
    return all((x["service"], x["failures"]) != (r["service"], r["failures"]) or ORDER[x["relation"]] > ORDER[r["relation"]] or x["points"] >= r["points"] + R["more_points"] for r in rejections)


def update(conn, org: str, incident_id: str) -> dict:
    """After a run: new suggestions, better reasons for open ones, and open ones that no longer hold are withdrawn. A decision of a person is never changed;
    a rejected pair comes back only with new evidence. In the caller's transaction."""
    _lock(conn, org)
    old = conn.execute("SELECT * FROM incident_links WHERE org_id=%s AND %s IN (incident_a, incident_b)", (org, incident_id))
    rows = _read(conn, org, incident_id)
    old = {(r["incident_a"], r["incident_b"]): r for r in old.fetchall()}
    got = {r["id"]: _profile(r) for r in rows.fetchall()}
    me, done = got.pop(incident_id, None), {"suggested": 0, "updated": 0, "withdrawn": 0, "again": 0}
    if me is None:
        return done
    found = {(c["a"], c["b"]): (c, got[c["b"] if c["a"] == incident_id else c["a"]]) for p in got.values() if (c := compare(me, p)).get("kind")}
    fresh = []
    for key, (c, other) in found.items():
        r = old.get(key)
        if r is None or r["state"] in ("rejected", "withdrawn") and new_evidence(c, r["rejections"]):
            fresh.append((c, other, r))
        elif r["state"] == "suggested":
            done["updated"] += _write(conn, org, c, me, other, r)
    kept = [f for k, f in found.items() if k in old and old[k]["state"] == "suggested"]
    strength = lambda f: (-ORDER[f[0]["relation"]], -f[0]["points"], abs(f[1]["start"] - me["start"]), f[1]["id"])  # of equally strong ones the closest in time
    room = {(f[0]["a"], f[0]["b"]) for f in sorted([*kept, *fresh], key=strength)[:R["shown"]]}
    for c, other, r in sorted(fresh, key=strength):
        if (c["a"], c["b"]) in room:
            _write(conn, org, c, me, other, r)
            done["again" if r and r["rejections"] else "suggested"] += 1
            if r and r["rejections"]:
                for i in (c["a"], c["b"]):
                    repo.add_audit(conn, org, i, "related_suggested_again", f"New evidence for a pair that was rejected before: {c['a']} and {c['b']}, now {c['relation']} with {c['points']} points.", actor=ACTOR)
    for key, r in old.items():
        if r["state"] == "suggested" and key not in found:
            done["withdrawn"] += conn.execute("UPDATE incident_links SET state='withdrawn', revision=revision+1, updated_at=now() WHERE id=%s AND org_id=%s", (r["id"], org)).rowcount
    return done


def _write(conn, org: str, c: dict, me: dict, other: dict, r: dict | None) -> bool:
    run = {p["id"]: p["run"] for p in (me, other)}
    reasons = {k: c[k] for k in ("same", "different", "parts", "cause", "rules")}
    values = (c["kind"], c["relation"], c["points"], run[c["a"]], run[c["b"]], Jsonb(reasons))
    if r is None:
        conn.execute("INSERT INTO incident_links (id,org_id,incident_a,incident_b,kind,relation,points,investigation_a,investigation_b,reasons) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", (str(uuid.uuid4()), org, c["a"], c["b"], *values))
        return True
    if r["state"] == "suggested" and (r["kind"], r["relation"], r["points"], str(r["investigation_a"]), str(r["investigation_b"]), r["reasons"]) == (*values[:5], reasons):
        return False
    conn.execute("UPDATE incident_links SET kind=%s, relation=%s, points=%s, investigation_a=%s, investigation_b=%s, reasons=%s, state='suggested', decided_by=NULL, decided_at=NULL, revision=revision+1, updated_at=now() WHERE id=%s AND org_id=%s", (*values, r["id"], org))
    return True


# ---------- for people ----------

_LIST = """SELECT k.*, o.id AS other, o.title, o.started_at, o.ended_at, me.started_at AS my_start, na.id AS newest_a, nb.id AS newest_b, na.review AS review_a, nb.review AS review_b
FROM incident_links k JOIN incidents me ON me.id=%(id)s AND me.org_id=k.org_id
JOIN incidents o ON o.org_id=k.org_id AND o.id = CASE WHEN k.incident_a=me.id THEN k.incident_b ELSE k.incident_a END
""" + "\n".join(f"""LEFT JOIN LATERAL (SELECT v.id, (SELECT d.action FROM decisions d WHERE d.org_id=k.org_id AND d.incident_id=k.incident_{x} AND d.investigation_id=v.id AND d.action IN ('confirm','reject','correct') ORDER BY d.created_at DESC, d.id LIMIT 1) AS review
  FROM investigations v WHERE v.org_id=k.org_id AND v.incident_id=k.incident_{x} ORDER BY v.created_at DESC LIMIT 1) n{x} ON true""" for x in "ab") + """
WHERE k.org_id=%(org)s AND %(id)s IN (k.incident_a, k.incident_b) AND k.state <> 'withdrawn'"""


def _shown(r: dict) -> dict:
    runs = {r["incident_a"]: str(r["investigation_a"]), r["incident_b"]: str(r["investigation_b"])}
    warn = [f"{r[f'incident_{x}']} was investigated again since; this rests on an earlier run." for x in "ab" if r[f"newest_{x}"] != r[f"investigation_{x}"]]
    warn += [f"A person did not agree with the diagnosis of {r[f'incident_{x}']}." for x in "ab" if r[f"review_{x}"] in ("reject", "correct")]
    return {"incident": {"id": r["other"], "title": r["title"], "start": r["started_at"].isoformat(), "end": r["ended_at"].isoformat() if r["ended_at"] else None}, "type": r["kind"], "relation": r["relation"], "meaning": MEANING[r["relation"]],
            "points": r["points"], "note": NOTE, **{k: r["reasons"][k] for k in ("same", "different", "parts", "cause", "rules")}, "investigations": runs, "state": r["state"], "revision": r["revision"],
            "decidedBy": r["decided_by"], "decidedAt": r["decided_at"].isoformat() if r["decided_at"] else None, "rejectedBefore": len(r["rejections"]), "warnings": warn}


def listed(conn, org: str, incident_id: str) -> dict:
    rows = conn.execute(_LIST, {"org": org, "id": incident_id}).fetchall()
    rows.sort(key=lambda r: (-ORDER[r["relation"]], -r["points"], abs(r["started_at"] - r["my_start"]), r["other"]))
    by = {s: [_shown(r) for r in rows if r["state"] == s] for s in ("suggested", "accepted", "rejected")}
    near = sorted(r["other"] for r in rows if r["kind"] == SIMILAR and r["state"] != "rejected" and abs(r["started_at"] - r["my_start"]) <= timedelta(days=R["repeated_days"]))
    return {"incidentId": incident_id, "suggestions": by["suggested"][:R["shown"]], "moreSuggestions": max(0, len(by["suggested"]) - R["shown"]), "accepted": by["accepted"], "rejected": by["rejected"],
            "repeatedPattern": {"incidents": near, "text": f"At least {len(near)} similar incidents within {R['repeated_days']} days. This is a repeated pattern, not a proof of one cause."} if len(near) >= R["repeated"] else None}


MOVES = {"accept": ("suggested", "accepted"), "reject": ("suggested", "rejected"), "reopen": (("accepted", "rejected"), "suggested")}


def decide(conn, org: str, incident_id: str, other: str, action: str, revision: int, actor: str | None, note: str = "") -> dict:
    """A person accepts, rejects or reopens. Only the link changes, and both incidents get an entry in the audit log. In the caller's transaction."""
    _lock(conn, org)
    a, b = sorted((incident_id, other))
    r = conn.execute("SELECT * FROM incident_links WHERE org_id=%s AND incident_a=%s AND incident_b=%s AND state<>'withdrawn' FOR UPDATE", (org, a, b)).fetchone()
    if not r:
        raise RunError(404, "not_found", "There is no such suggestion.")
    from_, to = MOVES[action]
    if r["state"] not in from_ if isinstance(from_, tuple) else r["state"] != from_:
        raise RunError(409, "already_decided", f"This suggestion was already {r['state']} by {r['decided_by']}. Reopen it to decide again." if r["decided_by"] else "This suggestion is still open, so there is nothing to reopen.", revision=r["revision"], state=r["state"])
    if r["revision"] != revision:
        raise RunError(409, "changed", "This suggestion has changed since you opened the page. Please load it again before you decide.", revision=r["revision"], state=r["state"])
    actor = actor or repo.ACTOR
    rejections = r["rejections"]
    if to == "rejected":
        rejections = [*rejections, _basis(r["reasons"] | {"relation": r["relation"], "points": r["points"]})]
    elif to == "suggested":
        rejections = []  # reopening takes the rejection back; the audit log keeps it
    decided = to != "suggested"
    conn.execute("UPDATE incident_links SET state=%s, decided_by=%s, decided_at=CASE WHEN %s THEN now() END, rejections=%s, revision=revision+1, updated_at=now() WHERE id=%s AND org_id=%s", (to, actor if decided else None, decided, Jsonb(rejections), r["id"], org))
    word = {"accept": "accepted", "reject": "rejected", "reopen": "reopened"}[action]
    detail = f"Relationship {word}: {a} and {b}, {r['relation']} ({r['kind']}), {r['points']} points, runs {r['investigation_a']} and {r['investigation_b']}. Nothing was merged, closed or deleted, and no root cause was confirmed." + (f" Note: {note}" if note else "")
    for i in (a, b):
        repo.add_audit(conn, org, i, f"related_{word}", detail, actor=actor)
    return {"incidentId": incident_id, "other": other, "state": to, "revision": r["revision"] + 1}
