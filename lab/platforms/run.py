"""Breaks three different platforms on purpose and writes down what AEGIS says, right or wrong. See README.md in this folder.

Every line of PLAN is one copy of a platform with its own processes and its own environment in AEGIS. The correct answers are written here before
the run and are never sent to AEGIS: the environments have neutral names (a1, a2, ...), and no log line says that something was broken on purpose."""
import argparse
import asyncio
import json
import os
import secrets
import signal
import subprocess
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
FRAUD, FOOD, TICKETS = "FraudScope (Node.js, MongoDB)", "Food orders (Python, PostgreSQL)", "Train tickets (Node.js, Java, Python)"
# platform, what is done to it, the service that is the true cause (empty: nothing is wrong, so no incident is right)
PLAN = [
    (FRAUD, "nothing is broken", ""),
    (FRAUD, "the database cannot be reached", "db:mongodb"),
    (FRAUD, "every answer of the database takes 0.4 seconds longer", "db:mongodb"),
    (FRAUD, "the backend stops completely", "fraudscope-api"),
    (FRAUD, "the secret key for sign-in is changed: all signed-in users are thrown out", "fraudscope-api"),
    (FOOD, "nothing is broken", ""),
    (FOOD, "a new version of the payment service has a bug", "payment"),
    (FOOD, "the card bank outside is slow, so payment waits 2 seconds", "payment"),
    (FOOD, "the database cannot be reached", "db:postgresql"),
    (FOOD, "a small bug: 2 of 100 payments fail", "payment"),
    (TICKETS, "nothing is broken", ""),
    (TICKETS, "the booking service stops completely", "booking"),
    (TICKETS, "a new version of the booking service is slow (0.9 seconds longer)", "booking"),
    (TICKETS, "the mail service fails, but the customers do not notice it", "mail"),
    (TICKETS, "five times more visitors, and everything works", ""),
]


class Wire:
    """A TCP connection to a database that can be cut or slowed down from outside, as a bad network does it."""
    def __init__(self, port: int, target: int):
        self.port, self.target, self.delay, self.cut, self.open = port, target, 0.0, False, set()

    async def start(self):
        await asyncio.start_server(self.join, "127.0.0.1", self.port)

    async def join(self, r, w):
        if self.cut:
            return w.close()
        r2, w2 = await asyncio.open_connection("127.0.0.1", self.target)
        self.open |= {w, w2}
        await asyncio.gather(self.copy(r, w2, False), self.copy(r2, w, True), return_exceptions=True)

    async def copy(self, r, w, answers):
        try:
            while data := await r.read(65536):
                if answers and self.delay:
                    await asyncio.sleep(self.delay)
                w.write(data)
                await w.drain()
        finally:
            w.close()
            self.open.discard(w)

    def set(self, cut=False, delay=0.0):
        self.cut, self.delay = cut, delay
        for w in list(self.open) if cut else []:
            w.close()


class Bank:
    """The card bank: an outside service that sends no telemetry."""
    def __init__(self, port: int):
        self.delay, bank = 0.0, self

        class Page(BaseHTTPRequestHandler):
            def do_GET(self):
                time.sleep(bank.delay)
                self.send_response(200)
                self.end_headers()

            def log_message(self, *_):
                pass

        threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", port), Page).serve_forever, daemon=True).start()


class Copy:
    def __init__(self, n: int, args, key: str):
        self.n, self.a, self.key, self.base, self.on = n, args, key, 21000 + n * 10, {}
        self.platform, self.what, self.truth = PLAN[n - 1]
        self.env, self.rate, self.asked, self.failed = f"a{n}", 1.0, 0, 0
        self.user = None

    def run(self, service: str, port: int, cmd: list, **env):
        full = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy") and not k.startswith("OTEL_")} | {
            "OTEL_SERVICE_NAME": service, "OTEL_RESOURCE_ATTRIBUTES": f"deployment.environment.name={self.env}", "OTEL_EXPORTER_OTLP_ENDPOINT": self.a.aegis + "/api/otlp",
            "OTEL_EXPORTER_OTLP_HEADERS": f"authorization=Bearer%20{self.key}", "OTEL_EXPORTER_OTLP_PROTOCOL": "http/protobuf", "OTEL_TRACES_EXPORTER": "otlp", "OTEL_METRICS_EXPORTER": "otlp",
            "OTEL_LOGS_EXPORTER": "otlp", "OTEL_BSP_SCHEDULE_DELAY": "10000", "OTEL_BLRP_SCHEDULE_DELAY": "10000", "PORT": str(port), "NO_PROXY": "localhost,127.0.0.1"} | env
        out = open(self.a.out / f"{self.env}-{service}.log", "ab")
        self.on[service] = (subprocess.Popen(cmd, env=full, stdout=out, stderr=out, start_new_session=True), port, cmd, env)

    def stop(self, service: str, how=signal.SIGTERM):
        p = self.on[service][0]
        if p.poll() is None:
            os.killpg(p.pid, how)
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:  # Node.js with OpenTelemetry saves its data, but does not end by itself
                os.killpg(p.pid, signal.SIGKILL)
                p.wait(20)

    def again(self, service: str, **env):
        _, port, cmd, old = self.on[service]
        self.stop(service)
        self.run(service, port, cmd, **old | env)

    async def start(self):
        a, b = self.a, self.base
        python = [str(a.python / "opentelemetry-instrument"), str(a.python / "python")]
        node = {"NODE_OPTIONS": "--require " + subprocess.check_output(["node", "-p", "require.resolve('@opentelemetry/auto-instrumentations-node/register')"], cwd=a.node_otel, text=True).strip()}
        if self.platform == FRAUD:
            self.wire = Wire(b + 5, a.mongo)
            await self.wire.start()
            self.run("fraudscope-api", b, ["node", str(a.fraudscope / "server.js")], MONGO_URI=f"mongodb://127.0.0.1:{b + 5}/{self.env}", JWT_SECRET=secrets.token_hex(24), **node)
        elif self.platform == FOOD:
            self.wire, self.bank = Wire(b + 5, a.postgres), Bank(b + 6)
            await self.wire.start()
            food = [*python, str(HERE / "food.py")]
            self.run("payment", b + 2, food, NEXT_URL=f"http://127.0.0.1:{b + 6}")
            self.run("orders", b + 1, food, NEXT_URL=f"http://127.0.0.1:{b + 2}", DATABASE_URL=f"host=127.0.0.1 port={b + 5} dbname={self.env} user=postgres", PGPASSWORD=os.environ.get("PLATFORM_TEST_PGPASSWORD", ""))
            self.run("menu", b, food, NEXT_URL=f"http://127.0.0.1:{b + 1}")
        else:
            self.run("mail", b + 2, [*python, str(HERE / "mail.py")])
            self.run("booking", b + 1, ["java", "-Xmx128m", f"-javaagent:{a.java_agent}", "-cp", str(a.java_classes), "Booking"], NEXT_URL=f"http://127.0.0.1:{b + 2}")
            self.run("site", b, ["node", str(HERE / "site.js")], NEXT_URL=f"http://127.0.0.1:{b + 1}", **node)

    def change(self, broken: bool):
        """Does what PLAN says, or takes it back."""
        w = self.what
        if "cannot be reached" in w:
            self.wire.set(cut=broken)
        elif "every answer of the database" in w:
            self.wire.set(delay=0.4 if broken else 0)
        elif "backend stops" in w:
            self.stop("fraudscope-api", signal.SIGKILL) if broken else self.again("fraudscope-api")
        elif "secret key" in w:
            self.old = self.old if not broken else self.on["fraudscope-api"][3]["JWT_SECRET"]
            self.again("fraudscope-api", JWT_SECRET=secrets.token_hex(24) if broken else self.old)
        elif "payment service has a bug" in w:
            self.again("payment", VERSION="2" if broken else "1")
        elif "card bank" in w:
            self.bank.delay = 2.0 if broken else 0
        elif "small bug" in w:
            self.again("payment", VERSION="3" if broken else "1")
        elif "booking service stops" in w:
            self.stop("booking", signal.SIGKILL) if broken else self.again("booking")
        elif "booking service is slow" in w:
            self.again("booking", VERSION="2" if broken else "1")
        elif "mail service fails" in w:
            self.again("mail", VERSION="2" if broken else "1")
        elif "more visitors" in w:
            self.rate = 5.0 if broken else 1.0

    async def customer(self, http: httpx.AsyncClient, n: int):
        url = f"http://127.0.0.1:{self.base}"
        try:
            if self.platform == FOOD:
                r = await http.post(url + "/order", json={"dish": "soup"})
            elif self.platform == TICKETS:
                r = await http.get(url + "/")
            else:
                me = {"email": f"{self.env}@example.com", "password": "only-for-this-test"}
                if not self.user:
                    r = await http.post(url + "/api/auth/register", json=me | {"name": "Test"})
                    if r.status_code != 201:
                        r = await http.post(url + "/api/auth/login", json=me)
                    self.user = {"authorization": "Bearer " + r.json()["token"]}
                pick = n % 5
                r = await (http.post(url + "/api/url/check", json={"targetUrl": "https://example.com/offer"}) if pick < 2 else http.post(url + "/api/scan/text", json={"text": "You won a prize, act now"}, headers=self.user) if pick == 2
                           else http.get(url + "/api/scan/vault", headers=self.user) if pick == 3 else http.post(url + "/api/auth/login", json=me))
            self.failed += r.status_code >= 400
        except (httpx.HTTPError, KeyError, ValueError):
            self.failed += 1
        self.asked += 1

    async def customers(self):
        n = 0
        async with httpx.AsyncClient(timeout=8, trust_env=False, limits=httpx.Limits(max_connections=100)) as http:
            while True:
                n += 1
                task = asyncio.create_task(self.customer(http, n))
                task.add_done_callback(lambda t: t.exception())
                await asyncio.sleep(1 / self.rate)


def now() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S")


async def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("fraudscope", "node-otel", "python", "java-agent", "java-classes", "out"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--aegis", default="http://127.0.0.1:8001")
    p.add_argument("--mongo", type=int, default=27117)
    p.add_argument("--postgres", type=int, default=5533)
    p.add_argument("--normal", type=float, default=36, help="minutes of normal work before anything is broken")
    p.add_argument("--broken", type=float, default=9)
    p.add_argument("--after", type=float, default=10)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)

    copies, apis = [], {}
    for n, (name, _, _) in enumerate(PLAN, 1):  # every copy is a company of its own, as in real life
        api = httpx.AsyncClient(base_url=a.aegis, trust_env=False, timeout=30, headers={"origin": "http://localhost:3000", "x-forwarded-for": f"10.9.0.{n}"})
        who = {"name": "Platform test", "email": f"platform-{secrets.token_hex(4)}@example.com", "password": secrets.token_hex(12)}
        (await api.post("/api/auth/signup", json=who)).raise_for_status()
        org = (await api.post("/api/orgs", json={"name": f"{name.split(' (')[0]} {n}"})).raise_for_status().json()
        api.headers["x-aegis-org"] = (org.get("org") or org)["id"]
        r = (await api.post("/api/telemetry/connections", json={"name": f"a{n}", "environment": f"a{n}", "source": "synthetic"})).raise_for_status()
        copies.append(Copy(n, a, r.json()["key"]))
        apis[f"a{n}"] = api

    found: dict[str, dict] = {c.env: {"incidents": {}} for c in copies}
    marks: dict[str, float] = {}

    async def watch():
        """Every 5 seconds: which incidents does AEGIS have? It asks as a member of the company does."""
        while True:
            for env, api in apis.items():
                try:
                    rows = (await api.get("/api/investigate")).json()["incidents"]
                except (httpx.HTTPError, ValueError, KeyError):
                    continue
                for i in rows:
                    if i["source"] != "submitted":
                        continue
                    end = (i.get("scope") or i).get("end") or (i.get("scope") or i).get("endedAt")
                    row = found[env]["incidents"].setdefault(i["id"], {"title": i["title"], "seen": time.time(), "at": now()})
                    row["ended"] = row.get("ended") or (time.time() if end else None)
            await asyncio.sleep(5)

    try:
        for c in copies:
            await c.start()
        await asyncio.sleep(25)
        jobs = [asyncio.create_task(c.customers()) for c in copies] + [asyncio.create_task(watch())]
        print(now(), "all platforms work", flush=True)
        await asyncio.sleep(a.normal * 60)
        early = {c.env: (c.asked, c.failed) for c in copies}
        print(now(), "requests, failed before:", early, flush=True)
        for c in copies:
            await asyncio.to_thread(c.change, True)
            marks[c.env] = time.time()
        print(now(), "broken", flush=True)
        await asyncio.sleep(a.broken * 60)
        for c in copies:
            got, api = found[c.env], apis[c.env]
            got["requests"], got["failedRequests"] = c.asked - early[c.env][0], c.failed - early[c.env][1]
            got["failedBefore"] = early[c.env][1]
            for iid, row in got["incidents"].items():
                runs = (await api.get(f"/api/incidents/{iid}/runs")).json()["runs"]
                if runs:
                    run = (await api.get(f"/api/incidents/{iid}/runs/{runs[0]['id']}")).json()["run"]
                    row["causes"] = [{"service": h["service"], "failure": h.get("failure"), "confidence": h.get("confidence")} for h in run["hypotheses"]]
            await asyncio.to_thread(c.change, False)
        print(now(), "repaired", flush=True)
        await asyncio.sleep(a.after * 60)
        for j in jobs:
            j.cancel()
    finally:
        for c in copies:
            for service in c.on:
                c.stop(service, signal.SIGKILL)
        rows = [{"platform": c.platform, "done": c.what, "truth": c.truth, "brokenAt": marks.get(c.env), **found[c.env], "incidents": list(found[c.env]["incidents"].values())} for c in copies]
        (a.out / "result.json").write_text(json.dumps(rows, indent=1))
        print(now(), "written", a.out / "result.json", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
