"""Does AEGIS notice a fault by itself, and does it stay quiet when nothing is wrong? Replays scenarios minute by minute through the automatic detection.

    PYTHONPATH=backend:backend/tests backend/.venv/bin/python lab/benchmark/detect.py [--new] [--out FILE] [ids...]

Needs the test database (docker compose up -d db) and makes its own throwaway database there; no message is sent. Without --new it replays the ten known
scenarios, which existed while the rules were written. --new replays other shops, weaker faults and long healthy times. All of it is synthetic.
--agent also asks the AI agent (real requests to Gemini, needs GEMINI_API_KEY) about every incident, without telling it what the rules found."""
import argparse
import json
import os
import pathlib
import sys
import time
from datetime import timedelta

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

NOISE = {"client_errors": 0.05, "slow_requests": 0.02, "warnings": 0.05}
SHOP = {"tiger-web": {"otter-cart": {"db:mysql": {}}, "heron-search": {}, "lynx-pictures": {}}}
OWN = {"tiger-web": 12, "otter-cart": 8, "db:mysql": 3, "heron-search": 60, "lynx-pictures": 25}


def _new(name, seconds, faults, every=2.0, noise=NOISE, tree=SHOP, own=OWN):
    faults = [{"service": s, "kind": k, "from_s": 0, "to_s": to, **more} for s, k, to, more in faults]
    return {"id": name, "before_s": 2700, "incident_s": seconds, "own_ms": own, "routes": {"/page": {"every_s": every, "tree": tree}}, "faults": faults, "noise": noise, "gaps": [], "expected": {"causes": [{"service": f["service"]} for f in faults]}}


NEW = [
    *(_new(f"H{n}", 3300, [], every=e, noise=x) for n, (e, x) in enumerate([(2, NOISE), (1, NOISE), (5, NOISE), (15, NOISE), (2, {"client_errors": 0.3, "slow_requests": 0.05, "warnings": 0.2}), (5, {"client_errors": 0.1, "slow_requests": 0.10, "warnings": 0.4})], 1)),
    _new("N01-cart-errors-half", 420, [("otter-cart", "errors", 300, {"share": 0.5})]),
    _new("N02-cart-errors-15-percent", 420, [("otter-cart", "errors", 420, {"share": 0.15})]),
    _new("N03-pictures-slow", 420, [("lynx-pictures", "slow", 420, {"extra_ms": 5000})]),
    _new("N04-search-slow-a-third", 420, [("heron-search", "slow", 420, {"extra_ms": 400, "share": 0.33})]),
    _new("N05-search-down", 420, [("heron-search", "down", 300, {})]),
    _new("N06-database-full", 420, [("db:mysql", "errors", 420, {"share": 0.6})]),
    _new("N07-web-front-errors", 420, [("tiger-web", "errors", 420, {"share": 0.3})]),
    _new("N08-pictures-memory", 420, [("lynx-pictures", "memory", 420, {"level": 0.97})]),
    _new("N09-search-cpu-only", 420, [("heron-search", "cpu", 420, {"level": 1.5})]),
    _new("N10-cart-errors-3-percent", 420, [("otter-cart", "errors", 420, {"share": 0.03})]),
    _new("N11-little-traffic", 420, [("otter-cart", "errors", 420, {"share": 0.5})], every=15),
    _new("N12-two-faults", 420, [("lynx-pictures", "slow", 420, {"extra_ms": 1500}), ("otter-cart", "errors", 420, {"share": 0.4})]),
]


ZOO = {"gate": {"basket-api": {"ledger": {"db:mongodb": {}}, "stamp-svc": {}}, "atlas": {"tiles": {}}}}
MS = {"gate": 9, "basket-api": 14, "ledger": 11, "db:mongodb": 4, "stamp-svc": 30, "atlas": 18, "tiles": 40}
_third = lambda name, faults: _new(name, 420, faults, tree=ZOO, own=MS)  # noqa: E731
UNSEEN = [  # a third shop. U1 and U2 were seen once while the instructions of the AI agent were changed; U3 to U8 were not
    _third("U1-ledger-errors", [("ledger", "errors", 420, {"share": 0.35})]),
    _third("U2-tiles-slow", [("tiles", "slow", 420, {"extra_ms": 1200, "share": 0.6})]),
    _third("U3-stamp-down", [("stamp-svc", "down", 420, {})]),
    _third("U4-mongodb-down", [("db:mongodb", "down", 420, {})]),
    _third("U5-atlas-memory", [("atlas", "memory", 420, {"level": 0.96})]),
    _third("U6-basket-errors-and-tiles-slow", [("basket-api", "errors", 420, {"share": 0.3}), ("tiles", "slow", 420, {"extra_ms": 2500})]),
    _third("U7-basket-slow", [("basket-api", "slow", 420, {"extra_ms": 900})]),
    _third("U8-gate-errors", [("gate", "errors", 420, {"share": 0.25})]),
]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("ids", nargs="*")
    p.add_argument("--new", action="store_true")
    p.add_argument("--unseen", action="store_true")
    p.add_argument("--out")
    p.add_argument("--agent", action="store_true")
    a = p.parse_args()
    todo = UNSEEN if a.unseen else NEW if a.new else json.loads((HERE / "scenarios.json").read_text(encoding="utf-8"))["scenarios"]
    todo = [s for s in todo if not a.ids or s["id"] in a.ids]

    import psycopg
    from conftest import ADMIN_URL
    from fastapi.testclient import TestClient
    from render import render
    from throwaway import database

    from app import ai_agent, alerts, config, db, detection, guard, main as web_app
    from app.intelligence import retrieval, scope

    build, rows, source = scope.build, [], "synthetic" if a.agent else "live"
    detection._ask_agent = lambda s, tell: None  # asked below, after the detection was measured
    os.environ["AEGIS_GEMINI_DAILY_CAP"] = "100000"
    os.environ |= {"AEGIS_REQUIRE_AUTH": "1", "AEGIS_TELEMETRY_MAX_RECORDS": "1000000", "AEGIS_TELEMETRY_MAX_MB": "3000", "AEGIS_TELEMETRY_TOTAL_MB": "4000"}
    guard.limiter.check = guard.limiter.check_all = guard.check_rate = lambda *a, **k: 0
    web_app.DATA_DIR = pathlib.Path("/nonexistent")
    sent: list = []
    alerts.later = lambda f, *a: f(*a)
    alerts.send = lambda org, iid, head, lines, emails=True, ask=None: sent.append((head, lines))

    async def nobody():
        pass

    detection.watch_forever = nobody  # the minutes are counted here
    with database(ADMIN_URL, "aegis_replay") as url:
        db.migrate(url)
        config.DATABASE_URL = url
        with TestClient(web_app.app) as web:
            web.post("/api/auth/signup", json={"name": "Replay", "email": "replay@example.com", "password": "only-for-this-replay"})
            for s in todo:
                org = web.post("/api/orgs", json={"name": f"Replay {s['id']}"}).json()["org"]["id"]
                h, k = {"x-aegis-org": org}, (org, "bench", source)
                key = web.post("/api/telemetry/connections", json={"name": "replay", "environment": "bench", "source": source}, headers=h).json()["key"]
                start = detection._now().replace(microsecond=0) - timedelta(seconds=s["incident_s"] + 90)
                for signal, requests in render(s, int(start.timestamp()) * 10**9, "bench").items():
                    for r in requests:
                        assert web.post(f"/api/otlp/v1/{signal}", json=r, headers={"authorization": f"Bearer {key}"}).status_code == 200
                with psycopg.connect(url) as c:  # as if every record had arrived when it was made
                    c.execute("SET session_replication_role = replica")
                    c.execute("UPDATE telemetry_records SET received_at = ts WHERE org_id = %s", (org,))
                detection.forget()
                sent.clear()
                opened, looks, slowest = None, 0, 0.0
                for t in range(-600, s["incident_s"] + 1, 60):
                    at = start + timedelta(seconds=t + 7)
                    detection._streams.setdefault(k, detection.Stream(*k, at)).seen = at
                    retrieval.build = scope.build = lambda o, sc, now, at=at: build(o, sc, at)  # what was known at that moment, nothing later
                    began = time.monotonic()
                    detection.round_once(at)
                    slowest, looks = max(slowest, time.monotonic() - began), looks + 1
                    if detection.known(*k).incident and opened is None:
                        opened = t + 7
                mine = [i for i in web.get("/api/investigate", headers=h).json()["incidents"] if i["source"] == "submitted"]
                causes = sorted({("db:" + c[13:].lower().replace("sql server", "mssql")) if (c := x.split(": ", 1)[1].split(" (")[0]).startswith("the database ") else c for _, lines in sent for x in lines if x.startswith("Suspected cause: ")})
                rows.append({"id": s["id"], "faults": [f"{f['service']} {f['kind']}" for f in s["faults"]], "wanted": sorted(c["service"] for c in s["expected"]["causes"]), "opened_after_s": opened, "incidents": [f"{i['severity']}: {i['title']}" for i in mine], "causes": causes,
                             "messages": [m[0] for m in sent], "looks": looks, "slowest_look_s": round(slowest, 2)})
                if a.agent and mine:
                    ai_agent.start(org, mine[0]["id"], "benchmark")
                    while (r := web.get(f"/api/incidents/{mine[0]['id']}/agent", headers=h).json()["last"])["state"] == "running":
                        time.sleep(1)
                    rows[-1]["agent"] = {"model": r["model"], "requests": r["requests"], "problem": r["problem"]} | (r["report"] or {})
                print(json.dumps(rows[-1]), flush=True)
    if a.out:
        pathlib.Path(a.out).write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
