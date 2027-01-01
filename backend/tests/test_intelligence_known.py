"""The ten known scenarios (eleven files) through the real intake, the real database and the real investigation. Synthetic data only: a good result
here says nothing about accuracy on real systems. The sealed variants are not used and not read."""
import json
import sys
from datetime import datetime, timedelta, timezone
from itertools import combinations
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row
from telemetry_data import moment, reported, run
from test_telemetry import connect, fresh, two  # noqa: F401
from test_tenancy import app, join, person  # noqa: F401

from app import otlp, telemetry_store
from app.intelligence import citations

LAB = Path(__file__).resolve().parents[2] / "lab" / "benchmark"
sys.path.insert(0, str(LAB))
from render import render  # noqa: E402

KNOWN = {s["id"]: s for s in json.loads((LAB / "scenarios.json").read_text(encoding="utf8"))["scenarios"]}
REGRESSIONS = {s["id"]: s for s in json.loads((LAB / "regressions.json").read_text(encoding="utf8"))["scenarios"]}  # not part of the benchmark


def store(url, connection, scenario, start):
    """What the intake does with each request, without HTTP."""
    data = render(scenario, int(start.timestamp()) * 1_000_000_000, "staging")
    with psycopg.connect(url, row_factory=dict_row) as conn:
        for signal, requests in data.items():
            for r in requests:
                c = telemetry_store.lock_connection(conn, connection["key"])
                rows, refused = otlp.normalize_all(signal, otlp.decode(signal, json.dumps(r).encode(), True), c, datetime.now(timezone.utc))
                got = telemetry_store.save(conn, c, otlp.SIGNALS[signal][0], rows, refused)
                conn.commit()
                assert not got["refused"], got


def checks(scenario, a) -> dict:
    """The checks of section 10 of the design, each on its own."""
    want, first = scenario["expected"], {}
    causes = [p["causes"][0] for p in a["problems"] if p["causes"]]
    named = {(c["service"], c["failure"]) for c in causes}
    out = {"answer": a["answer"] == want["answer"], "cause": named == {(c["service"], c["failure"]) for c in want["causes"]}}
    seen = {(o["service"], o["signal"]) for o in a["observed"]}
    out["observed"] = all((o["service"], o["signal"]) in seen for o in want["observed"])
    for label in ("direct", "indirect"):
        got = {c["service"]: sorted(x["service"] for x in c["impact"] if x["label"] == label) for c in causes}
        out[label] = got == {c["service"]: sorted(c[label]) for c in want["causes"]}
    status = {s["service"]: s["status"] for s in a["services"]}
    touched = {x["service"] for c in causes for x in c["impact"] if x["label"] in ("direct", "indirect", "possibly affected")} | {c["service"] for c in causes}
    out["false alarms"] = all(status[s] != "abnormal" and s not in touched for s in want["unaffected"])
    back = a["timeline"]["recovery"]
    out["recovery"] = (back["status"] == "recovered") == (want["recovery_s"] is not None)
    if want["recovery_s"] is not None:  # two reading intervals of 15 seconds
        out["recovery time"] = back["secondsAfterStart"] is not None and abs(back["secondsAfterStart"] - want["recovery_s"]) <= 30
    return out


@pytest.fixture(params=sorted(KNOWN | REGRESSIONS))
def known(request, two, test_db_url):  # noqa: F811
    a, _ = two
    s = (KNOWN | REGRESSIONS)[request.param]
    start = moment(60)
    store(test_db_url, a.conn, s, start)
    iid = reported(a, start, start + timedelta(seconds=s["incident_s"]))
    return s, a, iid


def test_known_scenario(known, monkeypatch):
    s, a, iid = known
    r = run(a, iid)
    assert r.status_code == 200, r.text
    result = r.json()
    got = checks(s, result["analysis"])
    assert all(got.values()), (got, json.dumps(result["analysis"], indent=1)[:12000])
    saved = a.get(f"/api/incidents/{iid}/runs/{result['investigationId']}").json()["snapshot"]
    assert saved["checksumOk"] and citations.problems(saved["content"]) == [] and saved["content"]["result"]["analysis"] == result["analysis"]
    again = run(a, iid).json()  # the same stored data gives the same result
    assert again["analysis"] == result["analysis"] and again["hypotheses"] == result["hypotheses"]


def test_which_known_scenarios_are_related(two, test_db_url, monkeypatch):  # noqa: F811
    """All eleven in one company, two hours apart, and one of them reported twice. The relation must follow the known causes, also for the pairs that have nothing in common."""
    a, _ = two
    monkeypatch.setenv("AEGIS_TELEMETRY_MAX_RECORDS", "1000000")
    monkeypatch.setenv("AEGIS_TELEMETRY_MAX_MB", "2000")
    monkeypatch.setenv("AEGIS_TELEMETRY_TOTAL_MB", "2000")
    ids, begin = {}, moment(60)
    for n, (name, s) in enumerate(sorted(KNOWN.items())):
        start = begin - timedelta(hours=2 * n)
        store(test_db_url, a.conn, s, start)
        ids[name] = reported(a, start, start + timedelta(seconds=s["incident_s"]))
        assert run(a, ids[name]).status_code == 200
        if name == "S03":
            ids["S03 again"] = reported(a, start + timedelta(seconds=20), start + timedelta(seconds=s["incident_s"]))
            assert run(a, ids["S03 again"]).status_code == 200
    causes = {n: {(c["service"], c["failure"]) for c in KNOWN[n[:3] if n == "S03 again" else n]["expected"]["causes"]} for n in ids}
    seen = {}
    for x, y in combinations(ids, 2):
        c = a.get(f"/api/incidents/{ids[x]}/related/{ids[y]}").json()
        seen[x, y] = c["relation"] or "not comparable"
        services = {s for s, _ in causes[x]} & {s for s, _ in causes[y]}
        want = {"not comparable"} if not causes[x] or not causes[y] else {"duplicate"} if {x, y} == {"S03", "S03 again"} else {"shared cause"} if causes[x] & causes[y] else {"similar", "unrelated"} if services else {"unrelated"}
        assert seen[x, y] in want, (x, y, c)
    assert set(seen.values()) >= {"duplicate", "unrelated", "not comparable"}, seen
    linked = {frozenset((x, y)) for x, y in seen if seen[x, y] in ("duplicate", "shared cause", "similar")}
    back = {v: k for k, v in ids.items()}
    assert {frozenset((n, back[s["incident"]["id"]])) for n, i in ids.items() for s in a.get(f"/api/incidents/{i}/related").json()["suggestions"]} <= linked
    print("\n".join(f"{x} + {y}: {r}" for (x, y), r in seen.items()))
