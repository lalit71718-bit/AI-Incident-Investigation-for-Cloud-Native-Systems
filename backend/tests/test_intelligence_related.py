"""Related incidents: the rules at their exact limits, and suggestions, decisions and companies in a real PostgreSQL."""
import json
import threading
from datetime import datetime, timedelta, timezone

import psycopg
import pytest
from psycopg.rows import dict_row
from telemetry_data import log, moment, reported, run, span
from test_intelligence_retrieval import MIN, shop  # noqa: F401
from test_intelligence_scoring import SEC, bad, decide, ok, world  # noqa: F401
from test_telemetry import connect, fresh, two  # noqa: F401
from test_tenancy import app, incident, join, person  # noqa: F401

from app import db
from app.intelligence import related
from app.intelligence.settings import RELATED as R, RELATED_SHA, SCORING, SCORING_SHA

T0 = datetime(2026, 5, 1, 10, tzinfo=timezone.utc)
iso = lambda d: d.isoformat()


# ---------- the rules, without a database ----------

def made(id_, start=0.0, minutes=60.0, service="pay", failure="errors", logs=("card refused",), hit=("order",), traces=(), environment="staging", source="live", read=None, earlier=None, **more):
    """A profile as the database gives it. traces: number -> minute at which it failed."""
    s, e = T0 + start * MIN, T0 + (start + minutes) * MIN
    row = lambda n, t, w, count: {"id": f"L{n}", "service": service, "window": w, "pattern": t, "count": count, "first": iso(s), "last": iso(e - SEC)}
    evidence = {"window": {"start": iso(s), "end": iso(e)}, "earlier": {"start": iso(s - 90 * MIN), "end": iso(s - 30 * MIN)}, "readAt": iso(read or e + 60 * MIN),
                "causes": [{"service": service, "failure": failure, "confidence": "high", "evidence": ["C1"], "impact": [{"service": h, "label": "direct", "evidence": ["W1"]} for h in hit] + [{"service": "fine", "label": "no observed fault", "evidence": ["S9"]}]}],
                "logs": [row(n, t, "incident", 10) for n, t in enumerate(logs, 1)] + [row(n + 50, t, "earlier", c) for n, (t, c) in enumerate((earlier or {}).items())],
                "patterns": [{"id": "P1", "origins": [service], "slowBy": [], "examples": [str(t) for t in dict(traces)]}] if traces else [],
                "traces": [{"id": f"T{n}", "traceId": str(t), "time": iso(T0 + m * MIN)} for n, (t, m) in enumerate(dict(traces).items(), 1)]}
    return {"id": id_, "title": id_, "environment": environment, "source": source, "run": "r", "review": None, "ok": True, "evidence": evidence, "start": s, "end": e} | more


def relation(a, b):
    c = related.compare(a, b)
    assert c == related.compare(b, a)  # the order never matters
    return c["relation"], c["points"]


def test_the_rules_are_those_of_the_design():
    assert {k: R[k] for k in ("service", "failure", "patterns", "affected", "minimum", "overlap", "days", "compared", "shown", "repeated", "repeated_days")} == {
        "service": 40, "failure": 25, "patterns": 25, "affected": 10, "minimum": 65, "overlap": 0.5, "days": 90, "compared": 200, "shown": 5, "repeated": 3, "repeated_days": 30}
    assert SCORING_SHA == "109979ac609f74f0b49c1b5589d544d6bee7313696e48ded1234b82ad21e3c68"  # Step 5 changed nothing in the scoring


def test_the_four_relations():
    a = made("a", traces={1: 10})
    assert relation(a, made("b", start=5, traces={1: 10})) == ("duplicate", 100)
    assert relation(a, made("b", start=300, traces={2: 310})) == ("shared cause", 100)
    assert relation(a, made("b", start=300, failure="slow")) == ("similar", 75)
    assert relation(a, made("b", start=300, service="mail", logs=("no route",), hit=())) == ("unrelated", 25)


@pytest.mark.parametrize("start,want", [(0, "duplicate"), (29, "duplicate"), (30, "duplicate"), (30.1, "shared cause"), (59, "shared cause"), (60, "shared cause")])
def test_half_of_the_shorter_window(start, want):
    assert relation(made("a"), made("b", start=start))[0] == want


def test_a_short_window_inside_a_long_one():
    assert relation(made("a", minutes=360), made("b", start=100, minutes=10))[0] == "duplicate"


@pytest.mark.parametrize("change", [{"service": "mail"}, {"failure": "slow"}])
def test_the_same_time_alone_is_never_a_duplicate(change):
    assert relation(made("a", traces={1: 10}), made("b", traces={1: 10}, **change))[0] in ("similar", "unrelated")


def test_a_duplicate_needs_a_shared_request_or_error():
    a, b = made("a", logs=()), made("b", logs=())
    c = related.compare(a, b)
    assert c["relation"] == "shared cause" and "not called duplicates" in c["different"][-1]["text"]
    assert relation(made("a", logs=("x",)), made("b", logs=("y",)))[0] == "shared cause"
    c = related.compare(made("a", logs=(), traces={7: 10}), made("b", logs=(), traces={7: 10}))
    assert c["relation"] == "duplicate" and "trace 7" in c["same"][-1]["text"] and c["same"][-1]["evidence"] == {"a": ["P1"], "b": ["P1"]}


def test_a_request_saved_by_only_one_run():
    """Only five examples of a pattern are saved. One that lies in both windows proves the common event, but only if the other run could have read it."""
    a, late = made("a", logs=(), traces={7: 40}), {"logs": (), "start": 20, "traces": {9: 75}}
    c = related.compare(a, made("b", **late))
    assert c["relation"] == "duplicate" and "trace 7 at 10:40:00" in c["same"][-1]["text"] and c["same"][-1]["evidence"] == {"a": ["T1", "P1"], "b": ["P1"]}
    assert relation(a, made("b", **late, read=T0 + 42 * MIN))[0] == "duplicate" and relation(a, made("b", **late, read=T0 + 41.9 * MIN))[0] == "shared cause"
    assert relation(made("a", logs=(), traces={7: 10}), made("b", **late))[0] == "shared cause"  # it failed before the common time
    assert relation(a, made("b", logs=(), start=20))[0] == "shared cause"  # b saved no failed request of this service at all


def test_usual_error_lines_connect_nothing():
    """10 lines in the incident. Before it, a window of the same length had 5 (twice as many now: counts) or 6 (usual noise)."""
    for before, points, want in ((5, 90, "duplicate"), (6, 65, "shared cause")):
        assert relation(made("a", hit=(), earlier={"card refused": before}), made("b", hit=(), earlier={"card refused": before})) == (want, points)


@pytest.mark.parametrize("mine,others,hit,points,want", [
    (("x", "y"), ("x", "z"), ("order",), 58, "unrelated"),       # 1 of 3 patterns
    (("x", "y"), ("x", "y"), ("other",), 65, "similar"),         # exactly the minimum
    (("x", "y", "z"), ("x", "y"), ("order",), 67, "similar"),    # 2 of 3
    (("x", "y", "z", "v"), ("x", "y"), ("order",), 62, "unrelated")])  # 2 of 4
def test_another_kind_of_failure_needs_65_points(mine, others, hit, points, want):
    assert relation(made("a", logs=mine), made("b", start=500, failure="slow", logs=others, hit=hit)) == (want, points)


def test_other_places_and_times_are_not_compared():
    a = made("a")
    for change, why in (({"environment": "production"}, "different environments"), ({"source": "synthetic"}, "different environments"), ({"start": 90 * 24 * 60 + 1}, "90 days")):
        c = related.compare(a, made("b", **change))
        assert not c["comparable"] and c["relation"] is None and why in c["why"][0]
    assert related.compare(a, made("b", start=90 * 24 * 60))["comparable"]


def test_incomplete_evidence_is_said_and_never_guessed():
    a, none = made("a"), made("b")
    none["evidence"]["causes"] = []
    for b, why in ((none, "named no suspected cause"), (made("b", evidence=None), "no saved telemetry investigation"), (made("b", ok=False), "checksum"), (made("b", review="reject"), "rejected the diagnosis"), (made("b", review="correct"), "corrected the diagnosis")):
        c = related.compare(a, b)
        assert (c["comparable"], c["relation"], c["points"]) == (False, None, 0) and why in c["why"][0] and c["why"][0].startswith("b: ")
    assert related.compare(a, made("b", review="confirm"))["comparable"]
    bare = related.compare(made("a", logs=(), hit=()), made("b", start=300, logs=(), hit=()))  # nothing to compare but the cause: no points for "both have none"
    assert (bare["relation"], bare["points"], bare["parts"]) == ("shared cause", 65, {"service": 40, "failure": 25, "patterns": 0, "affected": 0})


def test_several_causes_use_the_best_pair():
    a, b = made("a"), made("b")
    a["evidence"]["causes"].insert(0, {"service": "mail", "failure": "errors", "confidence": "low", "evidence": ["C2"], "impact": []})
    c = related.compare(a, b)
    assert c["relation"] == "duplicate" and c["cause"]["service"] == "pay" and "a has further suspected causes: mail (errors)" in [d["text"] for d in c["different"]]


def test_the_wording_claims_no_proof():
    for rel in ("shared cause", "unrelated"):
        assert "no proof" in related.MEANING[rel]
    assert "not a probability" in related.NOTE and "no proof of a shared cause" in related.NOTE


@pytest.mark.parametrize("now,back", [(("shared cause", 70, "pay", "errors"), False), (("shared cause", 84, "pay", "errors"), False), (("shared cause", 85, "pay", "errors"), True), (("duplicate", 70, "pay", "errors"), True),
                                      (("shared cause", 65, "pay", "slow"), True), (("shared cause", 65, "mail", "errors"), True), (("similar", 80, "pay", "errors"), False)])
def test_what_counts_as_new_evidence(now, back):
    c = {"relation": now[0], "points": now[1], "cause": {"service": now[2], "failures": [now[3]] * 2}}
    assert related.new_evidence(c, [{"relation": "shared cause", "points": 70, "service": "pay", "failures": ["errors"] * 2}]) is back


# ---------- with the database ----------

def event(a, start, tree=None, text="card service crashed", n=20, log_of="payment"):
    """15 good minutes, then n failing requests."""
    good = ok("order", ok("payment"))
    a.traffic.requests(start - 25 * MIN, 40, good).requests(start, n, tree or bad("order", bad("payment"))).requests(start + 60 * SEC, 30, good).write()
    if text:
        a.add(*(log(log_of, start + i * 3 * SEC, f"{text} for order {i}", "CRITICAL") for i in range(10)))


def looked(a, start, minutes=10):
    iid = reported(a, start, start + minutes * MIN)
    r = run(a, iid)
    assert r.status_code == 200 and r.json()["analysis"]["problems"], r.text[:300]
    return iid


rel = lambda a, iid, who=None: (who or a).get(f"/api/incidents/{iid}/related").json()
one = lambda a, x, y, who=None: (who or a).get(f"/api/incidents/{x}/related/{y}")
act = lambda who, x, y, action, revision, **k: who.post(f"/api/incidents/{x}/related/{y}", json={"action": action, "revision": revision, **k})


def links(a, cols="*"):
    return rows(a, f"SELECT {cols} FROM incident_links WHERE org_id=%s ORDER BY incident_a, incident_b", a.org)


def no_links(a):
    """Only for tests: the rules of the table do not allow it."""
    with psycopg.connect(a.url) as c:
        c.execute("ALTER TABLE incident_links DISABLE TRIGGER USER")
        c.execute("DELETE FROM incident_links")
        c.execute("ALTER TABLE incident_links ENABLE TRIGGER USER")


def rows(a, q, *p):
    with psycopg.connect(a.url, row_factory=dict_row) as c:
        return c.execute(q, p).fetchall()


@pytest.fixture()
def pair(world):  # noqa: F811
    """One event, reported by two people with slightly different times."""
    a = world
    event(a, a.start)
    a.x, a.y = looked(a, a.start), looked(a, a.start + 10 * SEC)
    return a


def test_one_event_reported_twice(pair):
    a = pair
    s, = rel(a, a.x)["suggestions"]
    assert (s["type"], s["relation"], s["state"], s["incident"]["id"], s["points"], s["revision"]) == ("duplicate", "duplicate", "suggested", a.y, 100, 1)
    assert rel(a, a.y)["suggestions"][0]["incident"]["id"] == a.x and len(links(a, "1 AS one")) == 1
    texts = " | ".join(x["text"] for x in s["same"])
    for t in ("The same suspected service: payment", "The same kind of failure", "error patterns of payment are the same", "affected services are the same: order", "overlap by", "failed or slow request"):
        assert t in texts
    for x in s["same"]:  # every reason leads to saved items of both runs
        assert set(x["evidence"]) == {a.x, a.y}
        for iid, items in x["evidence"].items():
            c = a.get(f"/api/incidents/{iid}/runs/{s['investigations'][iid]}").json()["snapshot"]["content"]
            assert items and set(items) <= {r["id"] for v in c.values() if isinstance(v, list) for r in v if isinstance(r, dict) and "id" in r}
    assert s["rules"] == {"version": R["version"], "sha256": RELATED_SHA} and one(a, a.x, a.y).json()["relation"] == "duplicate"


def test_the_same_cause_at_another_time_and_an_unrelated_incident(world):
    a = world
    for hours in (2, 4, 6):
        event(a, a.start - hours * 60 * MIN)
    other = a.start - 8 * 60 * MIN
    a.traffic.requests(other - 25 * MIN, 40, ok("mail")).requests(other, 20, bad("mail")).write()
    first, second, third = (looked(a, a.start - h * 60 * MIN) for h in (2, 4, 6))
    alone = looked(a, other)
    got = rel(a, first)
    assert {(s["type"], s["relation"], s["incident"]["id"]) for s in got["suggestions"]} == {("similar", "shared cause", second), ("similar", "shared cause", third)}
    assert "they began 2 hour(s) apart" in json.dumps(got) and "no proof that the cause is really the same" in got["suggestions"][0]["meaning"] and got["repeatedPattern"] is None
    event(a, a.start - 10 * 60 * MIN)
    looked(a, a.start - 10 * 60 * MIN)
    assert len(rel(a, first)["repeatedPattern"]["incidents"]) == 3
    assert rel(a, alone)["suggestions"] == []
    c = one(a, first, alone).json()
    assert (c["comparable"], c["relation"]) == (True, "unrelated") and "Different suspected services: " in json.dumps(c) and len(rows(a, "SELECT 1 FROM incident_links WHERE %s IN (incident_a,incident_b)", alone)) == 0


def test_similar_incidents_with_different_causes(world):
    """payment fails, and hours later it is slow with the same error lines: alike, but not the same suspected cause."""
    a = world
    late = a.start - 180 * MIN
    event(a, a.start), event(a, late, tree=ok("order", ok("payment", ms=900.0)))
    x, y = looked(a, a.start), looked(a, late)
    s, = rel(a, x)["suggestions"]
    assert (s["type"], s["relation"], s["points"], s["incident"]["id"]) == ("similar", "similar", 75, y) and "Their suspected causes differ" in s["meaning"]
    assert "Different kinds of failure" in " ".join(d["text"] for d in s["different"])


def test_two_different_faults_at_the_same_time(world):
    a = world
    event(a, a.start)
    a.traffic.requests(a.before, 40, ok("mail")).requests(a.start + 300 * SEC, 20, bad("mail")).write()
    x = looked(a, a.start, 4)                    # sees only payment
    y = looked(a, a.start + 290 * SEC, 5)        # sees only mail
    assert rel(a, x)["suggestions"] == rel(a, y)["suggestions"] == [] and one(a, x, y).json()["relation"] == "unrelated"


def test_incidents_without_a_diagnosis(pair):
    a = pair
    quiet = reported(a, a.start + 120 * SEC, a.start + 300 * SEC)
    never = reported(a, a.start, a.end)
    pasted = incident(a)
    run(a, quiet)
    for iid, why in ((quiet, "named no suspected cause"), (never, "no saved telemetry investigation"), (pasted, "no time window")):
        c = one(a, a.x, iid).json()
        assert not c["comparable"] and c["relation"] is None and why in " ".join(c["why"]), c
        assert rel(a, iid)["suggestions"] == []
    assert one(a, a.x, a.x).status_code == 400 and one(a, a.x, "nothing").status_code == 404


# ---------- people decide ----------

def test_only_four_roles_decide(pair):
    a = pair
    for role in ("developer", "auditor"):
        c = join(a.app, a, role, role)
        assert rel(a, a.x, c)["suggestions"] and one(a, a.x, a.y, c).status_code == 200
        for action in related.MOVES:
            assert act(c, a.x, a.y, action, 1).status_code == 403
    assert rel(a, a.x)["suggestions"][0]["revision"] == 1
    people, n = [a, *(join(a.app, a, role, role) for role in ("admin", "manager", "sre"))], 1
    for c in people:
        for action, state in (("accept", "accepted"), ("reopen", "suggested"), ("reject", "rejected"), ("reopen", "suggested")):
            r = act(c, a.y, a.x, action, n)
            assert r.status_code == 200 and (r.json()["state"], r.json()["revision"]) == (state, n + 1), r.text
            n += 1


def everything(a):
    """All that a relationship must never touch."""
    return {t: rows(a, f"SELECT count(*) AS n, md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) AS sum FROM {t} t WHERE org_id=%s {w}", a.org)[0]
            for t, w in (("incidents", ""), ("investigations", ""), ("investigation_snapshots", ""), ("telemetry_records", ""), ("decisions", ""), ("audit_log", "AND action NOT LIKE 'related%%'"))}


def test_a_decision_changes_only_the_link(pair):
    a = pair
    before, state = everything(a), a.get(f"/api/decisions?incidentId={a.x}").json()["state"]
    results = [a.get(f"/api/incidents/{i}/runs").json() for i in (a.x, a.y)]
    r = act(a, a.x, a.y, "accept", 1, note="same  night\nshift")
    assert r.json()["state"] == "accepted"
    got = rel(a, a.y)
    assert got["suggestions"] == [] and got["accepted"][0]["decidedBy"] and got["accepted"][0]["incident"]["id"] == a.x
    for i in (a.x, a.y):
        e = a.get(f"/api/audit/export?incidentId={i}").json()["entries"][-1]
        assert e["action"] == "related_accepted" and "Nothing was merged, closed or deleted, and no root cause was confirmed. Note: same night shift" in e["detail"] and e["actor"]
    act(a, a.x, a.y, "reopen", 2), act(a, a.x, a.y, "reject", 3)
    assert everything(a) == before and [a.get(f"/api/incidents/{i}/runs").json() for i in (a.x, a.y)] == results
    after = a.get(f"/api/decisions?incidentId={a.x}").json()
    assert after["state"] == state and [e["action"] for e in after["entries"]][-3:] == ["related_accepted", "related_reopened", "related_rejected"]


def test_conflicting_and_wrong_decisions_are_refused(pair):
    a = pair
    sre = join(a.app, a, "sre", "sre")
    assert act(a, a.x, a.y, "reopen", 1).status_code == 409
    out, gate = [], threading.Barrier(2)

    def go(who, action):
        gate.wait()
        out.append((action, act(who, a.x, a.y, action, 1)))

    t = [threading.Thread(target=go, args=x) for x in ((a, "accept"), (sre, "reject"))]
    [x.start() for x in t], [x.join() for x in t]
    assert sorted(r.status_code for _, r in out) == [200, 409]
    won = next(r.json()["state"] for _, r in out if r.status_code == 200)
    lost = next(r.json() for _, r in out if r.status_code == 409)
    assert lost["state"] == won and "Reopen it to decide again" in lost["error"] and links(a, "state") == [{"state": won}]
    assert len(rows(a, "SELECT 1 FROM audit_log WHERE org_id=%s AND action LIKE 'related%%'", a.org)) == 2  # one decision, one entry per incident
    for body in ({"action": "merge", "revision": 2}, {"action": "accept"}, {"action": "accept", "revision": "2"}, {"action": "accept", "revision": True}, {"action": "accept", "revision": 2, "note": 5}, [], {"action": ["accept"], "revision": 2}):
        assert a.post(f"/api/incidents/{a.x}/related/{a.y}", json=body).status_code == 400, body


def test_a_page_that_shows_an_old_suggestion(pair):
    a = pair
    run(a, a.x)  # the suggestion now rests on the newer run
    s, = rel(a, a.x)["suggestions"]
    assert s["revision"] == 2 and s["warnings"] == []
    r = act(a, a.x, a.y, "accept", 1)
    assert r.status_code == 409 and r.json()["code"] == "changed" and r.json()["revision"] == 2


def test_a_run_never_changes_a_decision(pair):
    a = pair
    act(a, a.x, a.y, "accept", 1)
    before = links(a)
    run(a, a.x), run(a, a.y)
    assert links(a) == before
    s, = rel(a, a.x)["accepted"]
    assert len(s["warnings"]) == 2 and "was investigated again since" in s["warnings"][0]


def test_a_rejected_pair_stays_away_without_new_evidence(pair):
    a = pair
    act(a, a.x, a.y, "reject", 1)
    before = links(a)
    for i in (a.x, a.y, a.x):
        run(a, i)
    got = rel(a, a.x)
    assert links(a) == before and got["suggestions"] == [] and len(got["rejected"]) == 1


def test_a_rejected_pair_comes_back_with_new_evidence(world):
    """At first the runs share only the cause (65 points and the affected service). Then error lines of both arrive."""
    a = world
    late = a.start - 120 * MIN
    event(a, a.start, text=None), event(a, late, text=None)
    x, y = looked(a, a.start), looked(a, late)
    s, = rel(a, x)["suggestions"]
    assert (s["relation"], s["points"]) == ("shared cause", 75) and act(a, x, y, "reject", 1).status_code == 200
    run(a, x)
    assert rel(a, x)["suggestions"] == []
    for start in (a.start, late):
        a.add(*(log("payment", start + i * SEC, f"card refused {i}") for i in range(10)))
    run(a, x)
    assert rel(a, x)["suggestions"] == []  # only one side has them: nothing is shared yet
    run(a, y)
    s, = rel(a, x)["suggestions"]
    assert (s["points"], s["rejectedBefore"], s["decidedBy"]) == (100, 1, None)
    assert [e["action"] for e in a.get(f"/api/audit/export?incidentId={x}").json()["entries"]].count("related_suggested_again") == 1
    assert act(a, x, y, "reject", s["revision"]).status_code == 200
    run(a, y)
    assert rel(a, x)["suggestions"] == [] and len(links(a, "1 AS one")) == 1


def test_a_suggestion_that_no_longer_holds_is_withdrawn(pair):
    a = pair
    with psycopg.connect(a.url) as c:
        c.execute("DELETE FROM telemetry_records WHERE org_id=%s", (a.org,))  # it became too old
    assert run(a, a.x).json()["outcome"] != "diagnosis"
    assert rel(a, a.x)["suggestions"] == rel(a, a.y)["suggestions"] == [] and links(a, "state") == [{"state": "withdrawn"}]
    assert act(a, a.x, a.y, "accept", 2).status_code == 404


def test_a_rejected_diagnosis_is_not_compared(pair):
    a = pair
    assert decide(a, a.x, "reject", hypothesisIndex=0).status_code == 200
    s, = rel(a, a.y)["suggestions"]
    assert "did not agree with the diagnosis" in s["warnings"][0]
    assert "rejected the diagnosis" in one(a, a.x, a.y).json()["why"][0]
    run(a, a.y)
    assert rel(a, a.y)["suggestions"] == []


# ---------- one row for a pair, and few suggestions ----------

def test_many_incidents_give_five_suggestions_at_most(world):
    a = world
    event(a, a.start)
    ids = [looked(a, a.start + i * SEC) for i in range(8)]
    got = rel(a, ids[-1])
    assert len(got["suggestions"]) == 5 and all(len(rel(a, i)["suggestions"]) <= 5 for i in ids)
    n = rows(a, "SELECT count(*) AS n, count(DISTINCT (incident_a, incident_b)) AS d FROM incident_links WHERE org_id=%s", a.org)[0]
    assert n["n"] == n["d"]
    assert [s["incident"]["id"] for s in got["suggestions"]] == ids[6:1:-1]  # all are equally strong, so the closest in time
    third = rel(a, ids[2])
    assert (len(third["suggestions"]), third["moreSuggestions"]) == (5, 2) and act(a, ids[2], third["suggestions"][0]["incident"]["id"], "reject", 1).status_code == 200
    third = rel(a, ids[2])
    assert (len(third["suggestions"]), third["moreSuggestions"]) == (5, 1)


def test_updates_at_the_same_time_give_one_row(pair):
    a = pair
    third = reported(a, a.start + 5 * SEC, a.end)
    run(a, third)
    no_links(a)
    gate, failed = threading.Barrier(6), []

    def go(iid):
        try:
            gate.wait()
            with db.connect(a.url) as c:
                related.update(c, a.org, iid)
        except Exception as e:
            failed.append(e)

    t = [threading.Thread(target=go, args=(i,)) for i in (a.x, a.y, third) * 2]
    [x.start() for x in t], [x.join() for x in t]
    assert not failed and links(a, "state, revision") == [{"state": "suggested", "revision": 1}] * 3


def test_an_error_here_never_loses_the_run(pair, monkeypatch):
    a, before = pair, links(pair)
    plain = run(a, a.x).json()
    monkeypatch.setattr(related, "_write", lambda *k: 1 / 0)
    r = run(a, a.x)
    assert r.status_code == 200 and r.json()["analysis"] == plain["analysis"] and r.json()["hypotheses"] == plain["hypotheses"]
    assert len(a.get(f"/api/incidents/{a.x}/runs").json()["runs"]) == 3 and len(links(a)) == len(before)


def test_relations_change_no_score(pair):
    """The same telemetry gives the same points with and without related incidents."""
    a = pair
    first = a.get(f"/api/incidents/{a.x}/runs").json()["runs"][-1]["id"]
    old = a.get(f"/api/incidents/{a.x}/runs/{first}").json()["snapshot"]["content"]
    act(a, a.x, a.y, "accept", 1)
    new = run(a, a.x).json()
    assert new["analysis"] == old["result"]["analysis"] and new["hypotheses"] == old["result"]["hypotheses"] and old["settings"]["scoring"] == SCORING and "related" not in json.dumps(old["settings"])


# ---------- companies ----------

def test_companies_never_see_or_connect_each_other(world, shop, monkeypatch):  # noqa: F811
    """Both companies have the same event with the same trace ids."""
    a, b = world, shop[1]
    from test_intelligence_scoring import Traffic
    b.traffic = Traffic(b)
    event(a, a.start), event(b, a.start)
    x, y, z = looked(a, a.start), looked(a, a.start + 5 * SEC), looked(b, a.start)
    assert [s["incident"]["id"] for s in rel(a, x)["suggestions"]] == [y] and rel(b, z)["suggestions"] == []
    for r in (b.get(f"/api/incidents/{x}/related"), one(b, x, y), one(b, z, x), one(a, x, z), act(b, x, y, "accept", 1), act(b, z, x, "accept", 1), act(a, x, z, "accept", 1)):
        assert r.status_code == 404 and x not in r.text and z not in r.text
    with db.read(a.url) as c:  # also below the API: a wrong company finds nothing
        assert related._read(c, b.org, x).fetchall() == [] and related.listed(c, b.org, x)["suggestions"] == [] and not related.look(c, a.org, x, z)["comparable"]
    with db.connect(a.url) as c:
        assert related.update(c, b.org, x) == {"suggested": 0, "updated": 0, "withdrawn": 0, "again": 0}
    assert len(links(a)) == 1 and rows(a, "SELECT 1 FROM incident_links WHERE org_id=%s", b.org) == []


NEW = "INSERT INTO incident_links (id,org_id,incident_a,incident_b,kind,relation,points,investigation_a,investigation_b,reasons{}) VALUES (gen_random_uuid(),%s,%s,%s,%s,%s,%s,%s,%s,'{{}}'{})"


def test_the_database_refuses_wrong_links(pair, shop):  # noqa: F811
    a, b = pair, shop[1]
    b.add(log("orders", a.start))
    z = reported(b, a.start, a.end)
    zr = run(b, z).json()["investigationId"]
    third = reported(a, a.start, a.end)
    tr = run(a, third).json()["investigationId"]
    runs = {z: zr, third: tr} | {i: a.get(f"/api/incidents/{i}/runs").json()["runs"][0]["id"] for i in (a.x, a.y)}
    no_links(a)

    def refused(error, org, i, j, kind="similar", relation="similar", points=70, ri=None, rj=None, more=("", ""), swap=False):
        i, j = sorted((i, j), reverse=swap)
        with pytest.raises(error), psycopg.connect(a.url) as c:
            c.execute(NEW.format(*more), (org, i, j, kind, relation, points, ri or runs[i], rj or runs[j]))

    E = psycopg.errors
    for org in (a.org, b.org):
        refused(E.ForeignKeyViolation, org, a.x, z)                                  # incidents of two companies
    refused(E.ForeignKeyViolation, b.org, a.x, a.y)
    lo, hi = sorted((a.x, a.y))
    refused(E.ForeignKeyViolation, a.org, lo, hi, ri=zr)                             # evidence of another company
    refused(E.ForeignKeyViolation, a.org, lo, hi, ri=tr)                             # evidence of another incident
    refused(E.CheckViolation, a.org, lo, hi, kind="duplicate", relation="shared cause")
    refused(E.CheckViolation, a.org, lo, hi, relation="unrelated")
    refused(E.CheckViolation, a.org, lo, hi, points=64)
    refused(E.CheckViolation, a.org, lo, hi, swap=True)
    refused(E.RaiseException, a.org, lo, hi, more=(",state,decided_by,decided_at", ",'accepted','x',now()"))
    with psycopg.connect(a.url) as c:
        c.execute(NEW.format("", ""), (a.org, lo, hi, "duplicate", "duplicate", 90, runs[lo], runs[hi]))
    refused(E.UniqueViolation, a.org, lo, hi)
    other = next(i for i in (third,))
    for q in ("DELETE FROM incident_links", "TRUNCATE incident_links", "UPDATE incident_links SET points=80", f"UPDATE incident_links SET revision=2, incident_b='{other}'", "UPDATE incident_links SET revision=2, state='accepted'",
              "UPDATE incident_links SET revision=2, state='accepted', decided_by='x', decided_at=now(), points=100", "UPDATE incident_links SET revision=5, state='accepted', decided_by='x', decided_at=now()", f"DELETE FROM incidents WHERE id='{lo}'"):
        with pytest.raises(psycopg.Error), psycopg.connect(a.url) as c:
            c.execute(q)
    with psycopg.connect(a.url) as c:
        c.execute("UPDATE incident_links SET revision=2, state='rejected', decided_by='x', decided_at=now()")
    for q in ("UPDATE incident_links SET revision=3, state='accepted'", "UPDATE incident_links SET revision=3, points=99", "UPDATE incident_links SET revision=3, state='withdrawn', decided_by=NULL, decided_at=NULL"):
        with pytest.raises(psycopg.errors.RaiseException), psycopg.connect(a.url) as c:
            c.execute(q)
    assert [(r["state"], r["revision"], r["points"]) for r in links(a)] == [("rejected", 2, 90)]


def test_a_comparison_names_the_runs_it_read(world):
    """The page opens the evidence of both incidents through these runs. Every run in the history says its outcome."""
    a = world
    event(a, a.start)
    x, y = looked(a, a.start), looked(a, a.start)
    seen = one(a, x, y).json()
    runs = {i: a.get(f"/api/incidents/{i}/runs").json()["runs"] for i in (x, y)}
    assert seen["investigations"] == {i: r[0]["id"] for i, r in runs.items()}
    assert [r[0]["outcome"] for r in runs.values()] == ["diagnosis", "diagnosis"]
