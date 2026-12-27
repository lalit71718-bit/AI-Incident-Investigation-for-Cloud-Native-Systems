"""The 30 live runs of the benchmark: real faults in the real test shop. See README.md, "Live runs".

    python lab/benchmark/live.py --api http://localhost:8000 --db postgresql://... --out live.jsonl

AEGIS takes the normal values from the 25 minutes before an incident, so no other fault may lie in there. One shop would need more than 13 hours.
Therefore ten complete shops run side by side, each with its own company in AEGIS, and each does three different scenarios one after another.
The injected faults and their real times stay in this program and in truth-*.jsonl; AEGIS never receives them. Needs docker, httpx and psycopg."""
import argparse
import json
import multiprocessing
import os
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import fault  # noqa: E402
from aegis import Company  # noqa: E402
from score import table  # noqa: E402

SHOPS, INTERVAL_S, SETTLE_S = 10, 10, 125  # the shop is read every 10 seconds; AEGIS calls a result preliminary for 2 minutes
FILES = ("compose.yaml", "compose.faults.yaml")
# Ten shops cannot share one port. And Docker's own health checks start a program in every container every 3 seconds: once a minute is enough
# after the start, so that ten shops do not slow each other down. Services, faults and telemetry stay as they are.
RARE = "healthcheck: { interval: 60s, start_period: 90s, start_interval: 2s }"
OVERRIDE = f"""services:
  api-gateway: {{ ports: !reset [], {RARE} }}
  jaeger: {{ ports: !reset [] }}
  order-service: {{ {RARE} }}
  payment-service: {{ {RARE} }}
  inventory-service: {{ {RARE} }}
  stock-db: {{ {RARE} }}
"""


def plan() -> list[list[dict]]:
    """For each shop its three runs. Each round holds every scenario once (6a twice, then 6b), and no shop gets the same scenario again."""
    s = {x["id"]: x for x in json.loads((HERE / "scenarios.json").read_text(encoding="utf-8"))["scenarios"]}
    slots = [["S01"] * 3, ["S02"] * 3, ["S03"] * 3, ["S04"] * 3, ["S05"] * 3, ["S06a", "S06a", "S06b"], ["S07"] * 3, ["S08"] * 3, ["S09"] * 3, ["S10"] * 3]
    out = [[{"run": f"{slots[(k + 3 * r) % 10][r]}-{r + 1}", "scenario": s[slots[(k + 3 * r) % 10][r]]} for r in range(3)] for k in range(SHOPS)]
    done = Counter(x["scenario"]["id"] for shop in out for x in shop)
    assert done == {k: v["live"]["runs"] for k, v in s.items()} and sum(done.values()) == 30, done
    return out


def compose(project: str, override: Path, *args: str, **env) -> str:
    r = subprocess.run(["docker", "compose", "-p", project, *(x for f in (*(HERE.parent / f for f in FILES), override) for x in ("-f", str(f))), *args], capture_output=True, text=True, timeout=300, env={"AEGIS_CONNECTION_KEY": "none", **os.environ, **env})
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[-600:])
    return r.stdout


class Traffic:
    """Customers: orders and stock questions at a steady rate, also while the shop is broken. Counts what they got."""

    def __init__(self, url: str):
        self.url, self.rates, self.seen, self.stop = url, {"/orders": 0.0, "/stock": 0.0}, [], threading.Event()
        self.pool, self.http = ThreadPoolExecutor(80), httpx.Client(trust_env=False, timeout=30, limits=httpx.Limits(max_connections=80))
        for path in self.rates:
            threading.Thread(target=self.go, args=(path,), daemon=True).start()

    def one(self, path: str):
        t = time.time()
        try:
            status = self.http.post(self.url + path, json={"item": "book", "card": "ok"} if path == "/orders" else {"item": "pen"}).status_code
        except httpx.HTTPError as e:
            status = type(e).__name__
        self.seen.append((t, path, status, (time.time() - t) * 1000))

    def go(self, path: str):
        due = time.time()
        while not self.stop.is_set():
            rate = self.rates[path]
            if not rate:
                time.sleep(0.2)
                due = time.time()
                continue
            self.pool.submit(self.one, path)
            due = max(due + 1 / rate, time.time() - 1)
            while (left := due - time.time()) > 0 and self.rates[path] == rate:
                time.sleep(min(left, 0.5))

    def between(self, a: float, b: float) -> dict:
        rows = [x for x in self.seen if a <= x[0] < b]
        return {p: dict(Counter(str(x[2]) for x in rows if x[1] == p)) | {"medianMs": round(sorted(x[3] for x in rows if x[1] == p)[sum(x[1] == p for x in rows) // 2])} for p in {x[1] for x in rows}}


def truth_of(s: dict, start: float, end: float) -> dict:
    """The expected answer of the scenario, with the measured recovery time instead of the planned one."""
    return s["expected"] | ({"recovery_s": round(end - start, 1)} if s["expected"]["recovery_s"] is not None else {})


def shop(k: int, runs: list[dict], a, lock) -> None:
    project, override = f"aegis-bench-{k}", a.work / f"override-{k}.yaml"
    override.write_text(OVERRIDE, encoding="utf-8")
    os.environ["COMPOSE_PROJECT_NAME"], fault.TRUTH = project, a.work / f"truth-{k}.jsonl"

    def write(r):
        with lock, a.out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(r | {"shop": k, "written": datetime.now(timezone.utc).isoformat(timespec="seconds")}) + "\n")
        print(datetime.now(timezone.utc).strftime("%H:%M:%S"), r["run"], r.get("setupFailed") or {n: v["ok"] for n, v in r["checks"].items()}, flush=True)

    try:
        company = Company(a.api, 500 + k, "lab")
        time.sleep(k * 2)
        compose(project, override, "up", "-d", "--wait", AEGIS_CONNECTION_KEY=company.key, AEGIS_OTLP_ENDPOINT=a.api_from_docker)
        gateway = compose(project, override, "ps", "-q", "api-gateway").strip()
        ip = subprocess.run(["docker", "inspect", gateway, "--format", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}"], capture_output=True, text=True, check=True).stdout.strip()
        traffic = Traffic(f"http://{ip}:8080")
    except Exception as e:
        for r in runs:
            write({"run": r["run"], "setupFailed": f"the shop did not start: {type(e).__name__}: {e}"})
        return
    try:
        for r in runs:
            s = r["scenario"]
            live = s["live"]
            began = time.time()
            traffic.rates.update({"/orders": live["orders_per_s"], "/stock": live["stock_per_s"]})
            try:
                time.sleep(a.before)
                if f := live["fault"]:
                    with fault.inject(f["name"], f["service"], f.get("share", 1.0), f.get("ms", 500), live["fault_seconds"]):
                        time.sleep(live["fault_seconds"])
                    t = json.loads(fault.TRUTH.read_text(encoding="utf-8").splitlines()[-1])
                    start, end = (datetime.fromisoformat(t[x]).timestamp() for x in ("start", "end"))
                else:
                    start = time.time()
                    time.sleep(120)
                    end = time.time()
                time.sleep(live["after_seconds"])
                until = end + live["after_seconds"]
                time.sleep(SETTLE_S)
                iso = lambda x: datetime.fromtimestamp(x, timezone.utc).isoformat(timespec="milliseconds")
                facts = {"run": r["run"], "scenario": s["id"], "injected": live["fault"], "start": iso(start), "end": iso(end), "windowEnd": iso(until), "customersBefore": traffic.between(began, start), "customersDuring": traffic.between(start, end), "customersAfter": traffic.between(end + 5, until)}
            except Exception as e:  # the test itself did not work: allowed to be repeated, and reported
                write({"run": r["run"], "setupFailed": f"{type(e).__name__}: {e}"})
                continue
            try:
                got = company.judge(a.db, iso(start), iso(until), truth_of(s, start, end), INTERVAL_S)
                write(facts | {"org": company.org} | got)
            except Exception as e:  # AEGIS did not answer: this counts against AEGIS
                write(facts | {"org": company.org, "notDone": f"{type(e).__name__}: {e}", "checks": {}})
        related(company, a, k)
    finally:
        traffic.stop.set()
        if not a.keep:
            compose(project, override, "down", "-v", "--timeout", "3")


def related(company: Company, a, k: int) -> None:
    """Is a relation shown between incidents that have nothing in common? The known truth decides, not the answer of AEGIS."""
    known = {s["id"]: {(c["service"], c["failure"]) for c in s["expected"]["causes"]} for s in json.loads((HERE / "scenarios.json").read_text(encoding="utf-8"))["scenarios"]}
    mine = [r for r in map(json.loads, a.out.read_text(encoding="utf-8").splitlines()) if r.get("org") == company.org and r.get("incident")]
    out = []
    for n, x in enumerate(mine):
        for y in mine[n + 1:]:
            c = company.call(f"/api/incidents/{x['incident']}/related/{y['incident']}")
            p, q = known[x["scenario"]], known[y["scenario"]]
            same_service = {s for s, _ in p} & {s for s, _ in q}
            allowed = ["not comparable"] if not p or not q else ["shared cause"] if p & q else ["similar", "unrelated"] if same_service else ["unrelated"]
            out.append({"a": x["run"], "b": y["run"], "relation": c["relation"] or "not comparable", "allowed": allowed})
    with (a.work / f"related-{k}.json").open("w", encoding="utf-8") as f:
        json.dump(out, f)


def main() -> None:
    p = argparse.ArgumentParser(description="Does the 30 live runs.")
    for x in ("--api", "--db"):
        p.add_argument(x, required=True)
    p.add_argument("--api-from-docker", default="http://host.docker.internal:8000/api/otlp")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--work", type=Path, default=Path("live-work"), help="for truth files, outside AEGIS")
    p.add_argument("--before", type=int, default=1560, help="seconds of normal work before each fault; less than 1500 is only for testing this program")
    p.add_argument("--only", help="for example S03-2,S10-1: repeats runs whose setup failed, each in a new shop")
    p.add_argument("--keep", action="store_true", help="leave the shops running")
    a = p.parse_args()
    if a.out.exists() and not a.only:
        sys.exit("This result exists already. Every started run counts, so it is not replaced.")
    a.work.mkdir(parents=True, exist_ok=True)
    a.work, a.out = a.work.resolve(), a.out.resolve()
    shops = plan()
    if a.only:
        shops = [[r] for s in shops for r in s if r["run"] in a.only.split(",")]
    minutes = max(sum(a.before + r["scenario"]["live"]["fault_seconds"] + r["scenario"]["live"]["after_seconds"] + SETTLE_S for r in s) for s in shops) / 60
    print(f"{sum(map(len, shops))} runs in {len(shops)} shops, about {minutes:.0f} minutes, until {datetime.now(timezone.utc) + timedelta(minutes=minutes):%H:%M} UTC", flush=True)
    lock, first = multiprocessing.Lock(), 20 if a.only else 0
    work = [multiprocessing.Process(target=shop, args=(k + first, s, a, lock)) for k, s in enumerate(shops)]
    for w in work:
        w.start()
    for w in work:
        w.join()
    rows = [json.loads(x) for x in a.out.read_text(encoding="utf-8").splitlines()]
    done = [r for r in rows if r.get("checks")]
    pairs = [x for f in sorted(a.work.glob("related-*.json")) for x in json.loads(f.read_text(encoding="utf-8"))]
    print(f"\n{len(done)} runs judged, {sum('setupFailed' in r for r in rows)} setups failed, {sum('notDone' in r for r in rows)} without an answer\n{table(done)}")
    print(f"\nPairs of incidents compared: {len(pairs)}. Wrong relations: {[x for x in pairs if x['relation'] not in x['allowed']] or 'none'}")


if __name__ == "__main__":
    main()
