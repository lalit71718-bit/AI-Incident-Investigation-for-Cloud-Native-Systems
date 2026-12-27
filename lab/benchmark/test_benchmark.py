"""Tests of the benchmark tools and the fault switches. No Docker and no network needed.

    python -m pytest lab/benchmark"""
import json
import random
import re
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import fault  # noqa: E402
import seal  # noqa: E402
from render import fingerprint, render  # noqa: E402
from scenario import expected, is_db, problems, walk  # noqa: E402

KNOWN = {s["id"]: s for s in json.loads((HERE / "scenarios.json").read_text(encoding="utf-8"))["scenarios"]}
T0 = 1_800_000_000_000_000_000
PRACTICE = [seal.variant(random.Random(f"practice {n} {i}"), n) for n in range(1, 11) for i in range(6)]  # openly drawn, never the sealed ones


def attrs(x):
    return {a["key"]: next(iter(a["value"].values())) for a in x["attributes"]}


def rows(data, outer, scope, inner):
    return [(attrs(r["resource"])["service.name"], x) for batch in data for r in batch[outer] for sc in r[scope] for x in sc[inner]]


def spans(s):
    out = []
    for service, x in rows(render(s, T0)["traces"], "resourceSpans", "scopeSpans", "spans"):
        a, t0, t1 = attrs(x), (int(x["startTimeUnixNano"]) - T0) / 1e9, (int(x["endTimeUnixNano"]) - T0) / 1e9
        out.append({"service": service, "id": x["spanId"], "parent": x.get("parentSpanId"), "trace": x["traceId"], "kind": x["kind"], "from": t0, "ms": (t1 - t0) * 1000, "error": bool(x["status"]), "code": int(a.get("http.status_code", 0)), "a": a})
    return out


def test_ten_known_scenarios_with_thirty_live_runs():
    assert sorted({s["based_on"] for s in KNOWN.values()}) == list(range(1, 11)) and sum(s["live"]["runs"] for s in KNOWN.values()) == 30
    assert all(not problems(s) for s in KNOWN.values())


@pytest.mark.parametrize("sid,answer,causes", [
    ("S01", "no fault found", []), ("S02", "suspected cause", [("order-service", "slow", ["api-gateway"], [])]), ("S03", "suspected cause", [("payment-service", "errors", ["order-service"], ["api-gateway"])]),
    ("S04", "suspected cause", [("payment-service", "not reachable", ["order-service"], ["api-gateway"])]), ("S05", "suspected cause", [("db:postgresql", "not reachable", ["inventory-service"], ["api-gateway", "order-service"])]),
    ("S06a", "suspected cause", [("payment-service", "cpu", ["order-service"], ["api-gateway"])]), ("S06b", "insufficient evidence", []), ("S07", "suspected cause", [("payment-service", "slow", ["order-service"], ["api-gateway"])]),
    ("S08", "suspected cause", [("payment-service", "errors", ["order-service"], ["api-gateway"]), ("inventory-service", "slow", ["api-gateway"], [])]), ("S09", "insufficient evidence", []),
    ("S10", "suspected cause", [("payment-service", "errors", ["order-service"], ["api-gateway"])])])
def test_expected_answers_are_the_ones_of_the_design(sid, answer, causes):
    e = KNOWN[sid]["expected"]
    assert e["answer"] == answer and [(c["service"], c["failure"], c["direct"], c["indirect"]) for c in e["causes"]] == causes
    assert e["recovery_s"] == (120 if sid == "S10" else None)


def test_live_faults_exist_in_the_test_shop():
    for s in KNOWN.values():
        f = s["live"]["fault"]
        assert (f is None) == (not s["faults"])
        if f:
            assert f["service"] in fault.FAULTS[f["name"]][1] and s["live"]["fault_seconds"] <= fault.MAX_SECONDS


@pytest.mark.parametrize("s", [*KNOWN.values(), *PRACTICE[::5]], ids=lambda s: s["id"])
def test_the_data_shows_the_fault_and_nothing_else(s):
    all_, times = spans(s), {(f["service"], f["kind"]): (f["from_s"], f["to_s"]) for f in s["faults"]}
    by = {x["id"]: x for x in all_}
    assert len(by) == len(all_)
    if not s["gaps"]:
        assert all(x["parent"] is None or by[x["parent"]]["trace"] == x["trace"] for x in all_)
    broken = [x for x in all_ if x["error"] and not 400 <= x["code"] < 500]
    assert all(any(a - 1 <= x["from"] < b + 9 for a, b in times.values()) for x in broken)  # nothing fails before the fault or after it
    reach = {n for c in expected({**s, "enough_data": True})["causes"] for n in (c["service"], *c["direct"], *c["indirect"])}
    assert {x["service"] for x in broken} <= reach
    if s["enough_data"]:
        for f in s["faults"]:
            if f["kind"] in ("errors", "down"):
                assert len({x["trace"] for x in broken}) >= 8
            if f["kind"] == "down" and not is_db(f["service"]):
                assert not [x for x in all_ if x["service"] == f["service"] and f["from_s"] <= x["from"] < f["to_s"]]
    assert not re.search(r"(?i)\bfaults?\b|\binject|\bexpected\b|unseen|synthetic|" + s["id"], json.dumps(render(s, T0)))  # the data does not tell the answer


def test_missing_data_is_really_missing():
    s = {**KNOWN["S03"], "gaps": [{"service": "payment-service", "data": "traces", "from_s": -1800, "to_s": 300}, {"service": "api-gateway", "data": "logs", "from_s": 0, "to_s": 300}]}
    assert not problems(s) and "payment-service" not in {x["service"] for x in spans(s)}
    times = [(int(x["timeUnixNano"]) - T0) / 1e9 for n, x in rows(render(s, T0)["logs"], "resourceLogs", "scopeLogs", "logRecords") if n == "api-gateway"]
    assert times and max(times) < 0


def test_same_scenario_same_data():
    s = KNOWN["S08"]
    assert fingerprint(s) == fingerprint(json.loads(json.dumps(s))) != fingerprint(KNOWN["S01"])


@pytest.mark.parametrize("change,word", [
    ({"expected": {**KNOWN["S03"]["expected"], "answer": "no fault found"}}, "expected"), ({"extra": 1}, "fields"), ({"routes": {}}, "routes"), ({"before_s": 60}, "before_s"), ({"own_ms": {}}, "own_ms"),
    ({"faults": [{"service": "nobody", "kind": "errors", "from_s": 0, "to_s": 9}]}, "unknown"), ({"faults": [{"service": "api-gateway", "kind": "down", "from_s": 0, "to_s": 9}]}, "first service"),
    ({"faults": [{"service": "db:postgresql", "kind": "cpu", "level": 1, "from_s": 0, "to_s": 9}]}, "database"), ({"faults": [{"service": "payment-service", "kind": "slow", "from_s": 0, "to_s": 9}]}, "extra_ms"),
    ({"faults": [{"service": "payment-service", "kind": "errors", "share": 7, "from_s": 0, "to_s": 9}]}, "share"), ({"gaps": [{"service": "payment-service"}]}, "gaps"), ({"noise": {"chaos": 1}}, "noise")])
def test_wrong_scenarios_are_explained(change, word):
    assert any(word in p for p in problems({**KNOWN["S03"], **change}))


def test_generated_variants_are_usable_and_different():
    assert all(not problems(s) and seal.fair(s) for s in PRACTICE) and len({s["id"] for s in PRACTICE}) == len(PRACTICE)
    for n in range(1, 11):
        mine = [s for s in PRACTICE if s["based_on"] == n]
        assert len({json.dumps(s["routes"], sort_keys=True) for s in mine}) == len(mine)
        assert {s["expected"]["answer"] for s in mine} == ({"no fault found"} if n == 1 else {"insufficient evidence"} if n == 9 else {"suspected cause", "insufficient evidence"} if n == 6 else {"suspected cause"})
        assert n != 8 or all(len(s["expected"]["causes"]) == 2 for s in mine)
        assert n != 7 or all(s["expected"]["causes"][0]["indirect"] for s in mine)
        assert all(s["expected"]["recovery_s"] for s in mine) == (n == 10)


def test_sealing_shows_nothing_and_notices_changes(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(seal, "SUMS", tmp_path / "sums.json")
    out = tmp_path / "x.sealed"
    monkeypatch.setattr(sys, "argv", ["seal.py", "--generate", "--out", str(out)])
    seal.main()
    shown, entry = capsys.readouterr().out + seal.SUMS.read_text(), json.loads(seal.SUMS.read_text())["sets"][0]
    inside = json.loads(seal.gzip.decompress(out.read_bytes()))["scenarios"]
    assert sorted(s["based_on"] for s in inside) == sorted([*range(1, 11)] * 2) and entry["count"] == 20 and entry["independent"] is False
    assert not any(n in shown for s in inside for n in (s["id"], *s["own_ms"], *s["routes"]))
    assert seal.verify(out, entry) == []
    assert seal.verify(out, {**entry, "tools_sha256": {**entry["tools_sha256"], "render.py": "0"}}) == ["render.py was changed after sealing."]
    with pytest.raises(FileExistsError):
        seal.main()
    data = bytearray(out.read_bytes())
    data[50] ^= 1
    out.write_bytes(data)
    assert seal.verify(out, entry)


def test_a_teammate_can_seal_own_files(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(seal, "SUMS", tmp_path / "sums.json")
    good, bad = tmp_path / "a.json", tmp_path / "b.json"
    good.write_text(json.dumps(PRACTICE[14]))
    bad.write_text(json.dumps({**PRACTICE[14], "expected": {}}))
    monkeypatch.setattr(sys, "argv", ["seal.py", "--pack", str(good), str(bad), "--author", "independent", "--out", str(tmp_path / "y")])
    with pytest.raises(SystemExit, match="Nothing was sealed"):
        seal.main()
    assert not (tmp_path / "y").exists() and "must be" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["seal.py", "--pack", str(good), "--author", "independent", "--out", str(tmp_path / "y")])
    seal.main()
    assert json.loads(seal.SUMS.read_text())["sets"][0]["independent"] is True


# ---------- the fault switches ----------
@pytest.fixture
def faults(monkeypatch):
    for name, cls in (("psycopg_pool", "ConnectionPool"),):  # the tests need no database driver
        m = types.ModuleType(name)
        setattr(m, cls, object)
        monkeypatch.setitem(sys.modules, name, m)
    monkeypatch.delitem(sys.modules, "faults", raising=False)
    import faults as f
    yield f
    f.active.clear()
    sys.modules.pop("faults", None)


@pytest.mark.parametrize("order", [{"kind": "rm -rf /"}, {}, {"kind": "slow", "seconds": 121}, {"kind": "slow", "seconds": True}, {"kind": "slow", "ms": "500"}, {"kind": "errors", "share": 2}, {"kind": "errors", "share": float("nan")},
                                   {"kind": "slow", "route": "/metrics"}, {"kind": "slow", "command": "ls"}, {"kind": "memory", "share": 1.0}, {"kind": "db-busy"}])
def test_only_listed_faults_within_limits(faults, order):
    with pytest.raises(ValueError):
        faults.start(order, lambda: 0)
    assert not faults.active


def test_a_fault_hits_its_share_and_ends_by_itself(faults):
    import asyncio
    faults.start({"kind": "errors", "share": 0.3, "route": "/charge", "seconds": 1}, lambda: 0)
    ask = lambda path: asyncio.run(faults.disturb(path))
    assert sum(ask("/charge") for _ in range(100)) == 30 and not any(ask(p) for p in ("/orders", "/metrics", "/healthz"))
    time.sleep(1.05)
    assert not any(ask("/charge") for _ in range(20))


def test_fault_script_refuses_everything_else():
    run = lambda *a: subprocess.run([sys.executable, str(HERE.parent / "fault.py"), *a], capture_output=True, text=True)
    assert run("--list").returncode == 0
    for a in (("format-disk",), ("down", "stock-db"), ("down", "collector"), ("errors", "payment-service; ls")):
        assert run(*a).returncode == 2
    for args in (("down", "order-service", 1, 500, 121), ("db-down", "order-service"), ("x",)):
        with pytest.raises(ValueError):
            with fault.inject(*args):
                pass


def test_a_normal_start_has_no_switch():
    shop, compose = (HERE.parent / "shop.py").read_text(encoding="utf-8"), (HERE.parent / "compose.yaml").read_text(encoding="utf-8")
    assert "LAB_FAULTS" not in compose and 'if os.environ.get("LAB_FAULTS") == "1"' in shop and "\nimport faults" not in shop


def test_aegis_knows_nothing_about_the_faults():
    root = HERE.parents[1]
    for part in ("backend/app", "lib", "app", "components"):
        for f in (root / part).rglob("*"):
            if f.suffix in (".py", ".ts", ".tsx", ".sql"):
                assert not any(w in f.read_text(encoding="utf-8") for w in ("LAB_FAULTS", "truth.jsonl", "unseen-checksums", "lab/fault", "benchmark/scenarios.json")), f
