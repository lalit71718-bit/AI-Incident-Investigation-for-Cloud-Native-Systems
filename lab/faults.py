"""Faults for the test shop. shop.py loads this file only when LAB_FAULTS=1; a normal start never does.

Runs inside a service. It listens on 127.0.0.1 of the container only, so nothing outside the container can reach it; lab/fault.py on the
same computer gets in with `docker compose exec`. It knows a fixed list of faults and runs no commands. Every fault ends by itself after
at most 120 seconds. No log line or span says that a fault was injected: AEGIS sees only what a real fault would show. For
the same reason nothing in this file may run while an exception of a request is raised: its name would be in the stack trace."""
import asyncio
import json
import os
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

from psycopg_pool import ConnectionPool

PORT, MAX_SECONDS = 8099, 120
LIMITS = {"share": (0.05, 1.0), "ms": (50, 6000), "seconds": (1, MAX_SECONDS)}
KINDS = ("slow", "errors", "cpu", "memory", "db-busy")
ROUTES = ("", "/orders", "/reserve", "/charge", "/stock")
active: dict[str, dict] = {}
lock = threading.Lock()
pools: list = []  # the database connections of inventory-service, set by shop.py


# ---------- faults ----------
def _on(kind: str) -> dict | None:
    f = active.get(kind)
    return f if f and time.monotonic() < f["until"] else None


def _hit(f: dict) -> bool:
    """The wanted share of requests, evenly spread and never random."""
    with lock:
        f["n"] += 1
        return int(f["n"] * f["share"] + 1e-9) > int((f["n"] - 1) * f["share"] + 1e-9)


async def disturb(path: str) -> bool:
    """Called for each request after its normal work. Slows it down, or answers True if it has to fail. The exception itself comes from
    shop.py, so that its stack trace does not name this file."""
    if path in ("/metrics", "/healthz"):
        return False
    if (f := _on("slow")) and f["route"] in ("", path) and _hit(f):
        await asyncio.sleep(f["ms"] / 1000)
    return bool((f := _on("errors")) and f["route"] in ("", path) and _hit(f))


def _burn(f):
    while _on("cpu") is f:
        sum(range(2000))


def _fill(f, used):
    held = []
    while _on("memory") is f and used() < f["share"]:
        held.append(bytearray(os.urandom(4096)) * 512)  # 2 MB, really written
    while _on("memory") is f:
        time.sleep(0.2)
    held.clear()


def _occupy(f):
    while _on("db-busy") is f:
        try:
            with ConnectionPool.connection(pools[0], timeout=2) as c:
                c.execute("SELECT pg_sleep(%s)", (f["ms"] / 1000,))
        except Exception:  # the pool is as busy for this query as for all others
            time.sleep(0.05)


def start(order: dict, used) -> dict:
    kind = order.get("kind")
    if kind not in KINDS or order.get("route", "") not in ROUTES or set(order) - {"kind", "route", "share", "ms", "seconds"}:
        raise ValueError("unknown fault")
    f = {"route": order.get("route", ""), "share": order.get("share", 1.0), "ms": order.get("ms", 500), "seconds": order.get("seconds", 30), "n": 0}
    for k, (low, high) in LIMITS.items():
        if isinstance(f[k], bool) or not isinstance(f[k], (int, float)) or not low <= f[k] <= high:
            raise ValueError(f"{k} must be between {low} and {high}")
    if kind == "memory" and f["share"] > 0.92:
        raise ValueError("memory: at most 0.92 of the limit")
    if kind == "db-busy" and not pools:
        raise ValueError("this service has no database")
    f["until"] = time.monotonic() + f["seconds"]
    active[kind] = f
    work = {"cpu": [(_burn, (f,))] * 2, "memory": [(_fill, (f, used))], "db-busy": [(_occupy, (f,))] * 5}.get(kind, [])
    for target, args in work:
        threading.Thread(target=target, args=args, daemon=True).start()
    return {"ok": True}


def serve(used) -> None:
    class Control(BaseHTTPRequestHandler):
        def do_POST(self):
            try:
                order = json.loads(self.rfile.read(min(int(self.headers.get("content-length", 0)), 1000)))
                if order == {"stop": True}:
                    active.clear()
                    status, out = 200, {"ok": True}
                else:
                    status, out = 200, start(order, used)
            except (ValueError, TypeError, AttributeError) as e:
                status, out = 400, {"error": str(e)}
            data = json.dumps(out).encode()
            self.send_response(status)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    threading.Thread(target=HTTPServer(("127.0.0.1", PORT), Control).serve_forever, daemon=True).start()


if __name__ == "__main__":  # the other end, started inside the container by lab/fault.py
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(urllib.request.Request(f"http://127.0.0.1:{PORT}", sys.argv[1].encode()), timeout=5) as r:
            print(r.read().decode())
    except urllib.error.HTTPError as e:
        sys.exit(e.read().decode())
    except OSError:
        sys.exit("The shop was started without faults. See lab/README.md.")
