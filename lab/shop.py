"""A small shop for checking telemetry: api-gateway -> order-service -> inventory-service (PostgreSQL) and payment-service.

One file, one image; OTEL_SERVICE_NAME chooses the service. Every service sends logs and traces over OTLP and offers Prometheus metrics at
/metrics. Nothing here is real: no money, no customers. The card number decides what happens, so every result is known in advance."""
import contextlib
import json
import logging
import os
import socket
import sys
import threading
import time

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.logging.handler import LoggingHandler
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, Counter, Gauge, Histogram, generate_latest
from psycopg_pool import ConnectionPool

SERVICE = os.environ["OTEL_SERVICE_NAME"]
URLS = {n: f"http://{n}:8080" for n in ("order-service", "inventory-service", "payment-service")}
STOCK = {"book": 100_000, "pen": 100_000}
faults = None
if os.environ.get("LAB_FAULTS") == "1":  # only with compose.faults.yaml
    import faults


class ImpatientPool(ConnectionPool):
    """Gives up a database call after 2 seconds, as most real services do. A normal start of the shop uses the plain pool."""
    def __init__(self, *a, **k):
        super().__init__(*a, kwargs={"connect_timeout": 2}, **k)
        faults.pools.append(self)

    @contextlib.contextmanager
    def connection(self, timeout=2):
        with super().connection(timeout=timeout) as c:
            timer = threading.Timer(2, self.hang_up, (c,))
            timer.start()
            try:
                yield c
            finally:
                timer.cancel()

    @staticmethod
    def hang_up(c):
        with socket.socket(fileno=os.dup(c.fileno())) as s:
            s.shutdown(socket.SHUT_RDWR)

# ---------- logs and traces ----------
resource = Resource.create()  # service name and environment come from OTEL_SERVICE_NAME and OTEL_RESOURCE_ATTRIBUTES
tracing, logs_out = TracerProvider(resource=resource), LoggerProvider(resource=resource)
tracing.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(), schedule_delay_millis=1000))
trace.set_tracer_provider(tracing)
logs_out.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter(), schedule_delay_millis=1000))


class JsonLines(logging.Formatter):
    def format(self, r):
        c = trace.get_current_span().get_span_context()
        out = {"time": self.formatTime(r), "level": r.levelname, "service": SERVICE, "message": r.getMessage()}
        if c.is_valid:
            out |= {"trace_id": f"{c.trace_id:032x}", "span_id": f"{c.span_id:016x}"}
        if r.exc_info:
            out["exception"] = self.formatException(r.exc_info)
        return json.dumps(out)


log = logging.getLogger("shop")
log.setLevel(logging.INFO)
screen = logging.StreamHandler(sys.stdout)
screen.setFormatter(JsonLines())
log.addHandler(screen)
log.addHandler(LoggingHandler(logger_provider=logs_out))

# ---------- metrics ----------
# Labels have few possible values: the route pattern, never the address that was called.
REQUESTS = Counter("http_requests_total", "Requests answered", ["method", "route", "status_code"])
LATENCY = Histogram("http_request_duration_seconds", "Time to answer", ["method", "route"], buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5))
MEMORY = Gauge("process_memory_utilization_ratio", "Memory in use, as a part of the container's limit")
POOL = Gauge("db_client_connections", "Database connections", ["state"]) if SERVICE == "inventory-service" else None


def memory_ratio() -> float:
    limit = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    for path in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):  # newer and older Linux
        try:
            limit = min(limit, int(open(path).read()))
        except (OSError, ValueError):  # not this kind of Linux, or no limit set
            pass
    return int(open("/proc/self/statm").read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / limit


MEMORY.set_function(memory_ratio)

pool: ConnectionPool | None = None
http = httpx.AsyncClient(timeout=5)
HTTPXClientInstrumentor.instrument_client(http)


@contextlib.asynccontextmanager
async def lifespan(_):
    global pool
    if SERVICE == "inventory-service":
        pool = (ImpatientPool if faults else ConnectionPool)(os.environ["DATABASE_URL"], min_size=1, max_size=5, open=True)
        with pool.connection() as c:
            c.execute("CREATE TABLE IF NOT EXISTS stock (item text PRIMARY KEY, amount int NOT NULL)")
            for item, n in STOCK.items():
                c.execute("INSERT INTO stock VALUES (%s,%s) ON CONFLICT (item) DO UPDATE SET amount=EXCLUDED.amount", (item, n))
    log.info("%s started", SERVICE)
    yield
    log.info("%s stopping", SERVICE)
    tracing.shutdown()
    logs_out.shutdown()


app = FastAPI(lifespan=lifespan)


def fail():
    try:
        raise RuntimeError("internal state is inconsistent")
    except RuntimeError:
        log.critical("request could not be completed", exc_info=True)
        raise


@app.middleware("http")
async def measure(request: Request, call_next):
    start, status = time.perf_counter(), 500
    try:
        response = await call_next(request)
        if faults and await faults.disturb(request.url.path):
            fail()
        status = response.status_code
        return response
    finally:
        route = getattr(request.scope.get("route"), "path", "unmatched")
        if route not in ("/metrics", "/healthz"):
            REQUESTS.labels(request.method, route, str(status)).inc()
            LATENCY.labels(request.method, route).observe(time.perf_counter() - start)


@app.exception_handler(Exception)
async def crashed(_: Request, e: Exception):
    return JSONResponse({"detail": "internal error"}, status_code=500)


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/metrics")
def metrics():
    if pool:
        s = pool.get_stats()
        idle = s.get("pool_available", 0)
        POOL.labels("idle").set(idle)
        POOL.labels("used").set(s.get("pool_size", 0) - idle)
        POOL.labels("max").set(s.get("pool_max", 0))
    return Response(generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)


async def call(service: str, path: str, body: dict) -> dict:
    r = await http.post(URLS[service] + path, json=body)
    if r.status_code >= 500:
        log.error("%s answered %s", service, r.status_code)
        raise HTTPException(502, f"{service} failed")
    if r.status_code >= 400:
        raise HTTPException(r.status_code, r.json().get("detail"))
    return r.json()


if SERVICE == "api-gateway":
    @app.post("/orders")
    async def order(body: dict, response: Response):
        ctx = trace.get_current_span().get_span_context()
        log.info("order received for %s", body.get("item"))
        headers = {"x-trace-id": f"{ctx.trace_id:032x}"}
        try:
            return JSONResponse(await call("order-service", "/orders", body), headers=headers)
        except HTTPException as e:
            return JSONResponse({"detail": e.detail}, status_code=e.status_code, headers=headers)

if SERVICE == "order-service":
    @app.post("/orders")
    async def place(body: dict):
        await call("inventory-service", "/reserve", {"item": body.get("item")})
        paid = await call("payment-service", "/charge", {"card": body.get("card")})
        log.info("order completed")
        return {"status": "completed", "payment": paid["status"]}

if SERVICE == "inventory-service":
    @app.post("/reserve")
    def reserve(body: dict):
        with trace.get_tracer("shop").start_as_current_span("UPDATE stock", kind=trace.SpanKind.CLIENT, attributes={"db.system.name": "postgresql"}), pool.connection() as c:
            left = c.execute("UPDATE stock SET amount=amount-1 WHERE item=%s AND amount>0 RETURNING amount", (body.get("item"),)).fetchone()
        if not left:
            log.warning("item not available: %s", body.get("item"))
            raise HTTPException(404, "item not available")
        return {"left": left[0]}

if SERVICE == "payment-service":
    @app.post("/charge")
    def charge(body: dict):
        card = body.get("card")
        if card == "declined":
            log.warning("payment declined")
            raise HTTPException(402, "payment declined")
        if card == "slow":
            time.sleep(0.4)
        try:
            return {"status": {"ok": "charged", "slow": "charged"}[card]}
        except KeyError:
            log.critical("payment rules are broken: unknown card type", exc_info=True)
            raise

if faults:
    faults.serve(memory_ratio)

    if SERVICE == "api-gateway":  # a second way to the stock, without order-service, so that two separate faults are possible
        @app.post("/stock")
        async def ask_stock(body: dict):
            headers = {"x-trace-id": f"{trace.get_current_span().get_span_context().trace_id:032x}"}
            try:
                return JSONResponse(await call("inventory-service", "/stock", body), headers=headers)
            except HTTPException as e:
                return JSONResponse({"detail": e.detail}, status_code=e.status_code, headers=headers)

    if SERVICE == "inventory-service":
        @app.post("/stock")
        def stock(body: dict):
            with trace.get_tracer("shop").start_as_current_span("SELECT stock", kind=trace.SpanKind.CLIENT, attributes={"db.system.name": "postgresql"}), pool.connection() as c:
                left = c.execute("SELECT amount FROM stock WHERE item=%s", (body.get("item"),)).fetchone()
            if not left:
                raise HTTPException(404, "item not available")
            return {"left": left[0]}

FastAPIInstrumentor.instrument_app(app, tracer_provider=tracing, excluded_urls="healthz,metrics", exclude_spans=["receive", "send"])
