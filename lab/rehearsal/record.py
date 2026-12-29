"""Records several copies of the dummy food shop, first working normally and then really broken, each in its own way.
Usage: python lab/rehearsal/record.py gaps|full OUT_FOLDER NORMAL_MINUTES BROKEN_MINUTES     (the files in AEGIS: 15 and 4)

gaps: as the shop is. full: with the data that the rehearsal recommends (food.py), and a health reading of every service each 15 seconds.
Needs a PostgreSQL for the shops at PORT_DB (default 5544, user postgres) and the packages of lab/platforms/README.md. export.py makes the files for AEGIS."""
import asyncio, json, os, pickle, signal, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import httpx, psycopg
H = Path(__file__).resolve().parent
sys.path.insert(0, str(H.parent / "platforms"))
from run import Bank, Wire  # noqa: E402
FULL, OUT, NORMAL, BROKEN, DB = sys.argv[1] == "full", Path(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4]), int(os.environ.get("PORT_DB", 5544))
OUT.mkdir(exist_ok=True, parents=True)
PLAN = [("healthy", "", "none"), ("payment-errors", "payment", "bug"), ("payment-slow", "payment", "bank"), ("payment-down", "payment", "stop:payment"),
        ("database-down", "db:postgresql", "cut"), ("orders-down", "orders", "stop:orders"), ("menu-down", "menu", "stop:menu")]
class Sink:
    def __init__(s, port, name):
        s.rows = []; sink = s
        class P(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            def do_POST(q):
                body = q.rfile.read(int(q.headers["content-length"])); sink.rows.append((time.time(), q.path.rsplit("/", 1)[1], body, q.headers.get("content-encoding", "")))
                q.send_response(200); q.send_header("content-type", "application/x-protobuf"); q.send_header("content-length", "0"); q.end_headers()
            def log_message(q, *_): pass
        threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", port), P).serve_forever, daemon=True).start()
class Copy:
    def __init__(s, n, name, truth, how):
        s.name, s.truth, s.how, s.b, s.on, s.asked, s.failed = name, truth, how, 22000 + n * 10, {}, 0, 0
        s.db = "food" + str(n)
    def run(s, svc, port, **env):
        e = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")} | {"OTEL_SERVICE_NAME": svc, "OTEL_RESOURCE_ATTRIBUTES": "deployment.environment.name=shop", "OTEL_EXPORTER_OTLP_ENDPOINT": f"http://127.0.0.1:{s.b+7}",
            "OTEL_EXPORTER_OTLP_PROTOCOL": "http/protobuf", "OTEL_TRACES_EXPORTER": "otlp", "OTEL_METRICS_EXPORTER": "otlp", "OTEL_LOGS_EXPORTER": "otlp", "OTEL_PYTHON_LOGGING_AUTO_INSTRUMENTATION_ENABLED": "true",
            "OTEL_METRIC_EXPORT_INTERVAL": "15000", "PORT": str(port), "FULL": "1" if FULL else ""} | env
        f = open(OUT / f"{s.name}-{svc}.log", "ab")
        s.on[svc] = (subprocess.Popen([str(Path(sys.executable).parent / "opentelemetry-instrument"), sys.executable, str(H / "food.py")], env=e, stdout=f, stderr=f, start_new_session=True), port, env)
    def stop(s, svc, how=signal.SIGTERM):
        p = s.on[svc][0]
        if p.poll() is None: os.killpg(p.pid, how); p.wait(15)
    async def start(s):
        s.sink = Sink(s.b + 7, s.name); s.wire = Wire(s.b + 5, DB); await s.wire.start(); s.bank = Bank(s.b + 6)
        s.run("payment", s.b+2, NEXT_URL=f"http://127.0.0.1:{s.b+6}")
        s.run("orders", s.b+1, NEXT_NAME="payment", NEXT_URL=f"http://127.0.0.1:{s.b+2}", DATABASE_URL=f"host=127.0.0.1 port={s.b+5} dbname={s.db} user=postgres")
        s.run("menu", s.b, NEXT_NAME="orders", NEXT_URL=f"http://127.0.0.1:{s.b+1}")
    def break_(s):
        if s.how == "bug": _, port, env = s.on["payment"]; s.stop("payment"); s.run("payment", port, **env, VERSION="2")
        elif s.how == "bank": s.bank.delay = 2.0
        elif s.how == "cut": s.wire.set(cut=True)
        elif s.how.startswith("stop:"): s.stop(s.how[5:], signal.SIGKILL)
    async def health(s):
        from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest
        while True:
            m = ExportMetricsServiceRequest()
            for svc, (p, port, _) in s.on.items():
                try: _, w = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port), 2); w.close(); up = 1
                except (OSError, asyncio.TimeoutError): up = 0
                q = m.resource_metrics.add()
                for k, v in (("service.name", svc), ("deployment.environment.name", "shop")): q.resource.attributes.add(key=k).value.string_value = v
                x = q.scope_metrics.add().metrics.add(name="up", unit="1"); x.gauge.data_points.add(time_unix_nano=time.time_ns(), as_double=up)
            s.sink.rows.append((time.time(), "metrics", m.SerializeToString(), "")); await asyncio.sleep(15)
    async def customers(s):
        async with httpx.AsyncClient(timeout=10, trust_env=False) as h:
            async def one():
                try: r = await h.post(f"http://127.0.0.1:{s.b}/order", json={"dish": "soup"}); s.failed += r.status_code >= 400
                except httpx.HTTPError: s.failed += 1
                s.asked += 1
            jobs = set()
            while True:
                t = asyncio.create_task(one()); jobs.add(t); t.add_done_callback(jobs.discard); await asyncio.sleep(0.7)
def save(c, broken, end): 
    pickle.dump({"name": c.name, "truth": c.truth, "broken": broken, "end": end, "asked": c.asked, "failed": c.failed, "failedBefore": c.fb, "rows": list(c.sink.rows)}, open(OUT / (c.name + ".pkl"), "wb"))
async def main():
    cs = [Copy(n, *p) for n, p in enumerate(PLAN)]
    with psycopg.connect(f"host=127.0.0.1 port={DB} user=postgres", autocommit=True) as a:
        for c in cs:
            a.execute(f"drop database if exists {c.db}"); a.execute(f"create database {c.db}")
    for c in cs:
        with psycopg.connect(f"host=127.0.0.1 port={DB} user=postgres dbname={c.db}") as a: a.execute("create table orders (id serial primary key, dish text)")
    try:
        for c in cs: await c.start()
        await asyncio.sleep(20)
        jobs = [asyncio.create_task(x) for c in cs for x in ([c.customers(), c.health()] if FULL else [c.customers()])]
        await asyncio.sleep(NORMAL * 60)
        for c in cs: c.fb = c.failed
        print("before", {c.name: (c.asked, c.failed) for c in cs}, flush=True)
        t = time.time()
        await asyncio.gather(*(asyncio.to_thread(c.break_) for c in cs if c.how != "cut")); [c.break_() for c in cs if c.how == "cut"]
        save(cs[0], t, None)  # the healthy recording so far, for the pretend failures
        await asyncio.sleep(BROKEN * 60); end = time.time()
        print("after", {c.name: (c.asked, c.failed) for c in cs}, flush=True)
        await asyncio.sleep(20)
        for c in cs: save(c, t, end)
    finally:
        for c in cs:
            for s in c.on: c.stop(s, signal.SIGKILL)
    print("saved", flush=True); os._exit(0)
asyncio.run(main())
