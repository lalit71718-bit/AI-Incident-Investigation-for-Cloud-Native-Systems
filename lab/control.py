"""The agent that AEGIS may ask to act on the test shop. Standard library only. It knows two operations:
- restart: for the four services of the shop
- rollback: takes one commit back in the Git repository of the payment service and sends the result through the normal pipeline (pipeline.py)

    AEGIS_DEMO_CONTROL_TOKEN=<at least 32 characters> python lab/control.py

- It listens on 127.0.0.1 only and wants the token in every request.
- It has its own list of operations and services, so a mistake in AEGIS cannot widen it. Nothing from a request becomes part of a command, except a
  service name that was found in SERVICES and a commit of 40 hexadecimal characters that must be the one that is live. There is no shell, and no way to name a container, a file, an option or a command.
- It touches only the compose project aegis-lab.
- A run id that was used before gives the old answer again and restarts nothing."""
from __future__ import annotations

import hmac
import json
import os
import re
import subprocess
import sys
import threading
import time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pipeline

HERE = Path(__file__).resolve().parent
PORT, PROJECT = 8098, "aegis-lab"
SERVICES = ("api-gateway", "order-service", "inventory-service", "payment-service")
OPERATIONS = ("restart", "rollback")
RELEASED = (pipeline.SERVICE,)  # only this service has a pipeline
RUN = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
HEALTHY_S = 45


def docker(*args: str, seconds: int = 30) -> str:
    r = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=seconds, stdin=subprocess.DEVNULL)
    if r.returncode:
        raise RuntimeError("docker refused")
    return r.stdout


def container(service: str) -> dict | None:
    """The one container of this service in the shop. Labels are set by docker compose."""
    ids = docker("ps", "-a", "-q", "--filter", f"label=com.docker.compose.project={PROJECT}", "--filter", f"label=com.docker.compose.service={service}").split()
    if len(ids) != 1:
        return None
    c = json.loads(docker("inspect", ids[0]))[0]
    s, labels = c["State"], (c.get("Config") or {}).get("Labels") or {}
    return {"version": labels.get("shop.version"), "commit": labels.get("shop.commit"), "id": ids[0], "state": s["Status"], "health": (s.get("Health") or {}).get("Status"), "startedAt": s["StartedAt"]}


class Shop:
    def __init__(self):
        self.one, self.done = threading.Lock(), OrderedDict()

    def status(self) -> list[dict]:
        found = {s: container(s) for s in SERVICES}
        return [{"service": s, "state": c["state"] if c["health"] in (None, "healthy") else f"{c['state']} ({c['health']})", "startedAt": c["startedAt"]} | ({"version": c["version"], "commit": c["commit"]} if c["commit"] else {}) for s, c in found.items() if c]

    def restart(self, service: str) -> tuple[int, dict]:
        before = container(service)
        if not before:
            return 409, {"error": f"{service} does not run in the test shop.", "attempted": False}
        try:
            docker("restart", "--time", "5", before["id"], seconds=30)
        except (RuntimeError, subprocess.TimeoutExpired):
            return 500, {"error": "Docker did not restart the service.", "attempted": True}
        until = time.monotonic() + HEALTHY_S
        while time.monotonic() < until:
            now = container(service)
            if now and now["state"] == "running" and now["health"] in (None, "healthy") and now["startedAt"] != before["startedAt"]:
                return 200, {"operation": "restart", "service": service, "state": "running", "startedBefore": before["startedAt"], "startedAfter": now["startedAt"]}
            time.sleep(0.5)
        return 500, {"error": f"The service was restarted, but was not healthy again after {HEALTHY_S} seconds.", "attempted": True}

    def rollback(self, service: str, commit: str) -> tuple[int, dict]:
        try:
            out = pipeline.take_back(commit)
        except pipeline.Stopped as e:
            return 500 if e.touched else 409, {"error": str(e), "attempted": e.touched}
        return 200, {"operation": "rollback", "service": service, "state": "running"} | out

    def run(self, order) -> tuple[int, dict]:
        wanted = {"operation", "service", "run"} | ({"commit"} if isinstance(order, dict) and order.get("operation") == "rollback" else set())
        if not isinstance(order, dict) or set(order) != wanted or not all(isinstance(v, str) for v in order.values()):
            return 400, {"error": "An order has exactly: operation, service, run, and for a rollback the commit."}
        if order["operation"] not in OPERATIONS or order["service"] not in SERVICES or not RUN.fullmatch(order["run"]) or "commit" in wanted and (order["service"] not in RELEASED or not pipeline.SHA.fullmatch(order["commit"])):
            return 400, {"error": "This operation or service is not on the list."}
        if not self.one.acquire(blocking=False):
            return 409, {"error": "Another operation is running.", "attempted": False}
        try:
            what = (order["operation"], order["service"], order.get("commit"))
            if old := self.done.get(order["run"]):
                return old if old[2:] == (what,) else (409, {"error": "This run was already used for another order.", "attempted": False})
            try:
                status, out = self.rollback(order["service"], order["commit"]) if "commit" in order else self.restart(order["service"])
            except Exception as e:  # noqa: BLE001  the caller always gets an answer, without details of this computer
                print(f"failed: {type(e).__name__}", file=sys.stderr, flush=True)
                status, out = 500, {"error": "The agent could not work with Docker or Git.", "attempted": True}
            self.done[order["run"]] = (status, out, what)
            while len(self.done) > 1000:
                self.done.popitem(last=False)
            return status, out
        finally:
            self.one.release()


def server(token: str, shop: Shop, port: int = PORT) -> ThreadingHTTPServer:
    if len(token) < 32:
        raise SystemExit("Set AEGIS_DEMO_CONTROL_TOKEN to at least 32 characters, the same as for AEGIS.")

    class Control(BaseHTTPRequestHandler):
        timeout = 10

        def answer(self, status: int, out: dict) -> None:
            data = json.dumps(out).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def known(self) -> bool:
            ok = hmac.compare_digest(self.headers.get("authorization", "").encode(), f"Bearer {token}".encode())
            if not ok:
                self.answer(401, {"error": "The token is wrong."})
            return ok

        def do_GET(self) -> None:
            if not self.known():
                return
            if self.path != "/status":
                return self.answer(404, {"error": "Not found."})
            try:
                self.answer(200, {"services": shop.status()})
            except Exception:  # noqa: BLE001
                self.answer(500, {"error": "The agent could not work with Docker."})

        def do_POST(self) -> None:
            if not self.known():
                return
            if self.path != "/run":
                return self.answer(404, {"error": "Not found."})
            try:
                size = int(self.headers.get("content-length", 0))
                order = json.loads(self.rfile.read(size)) if 0 < size <= 1000 else None
            except ValueError:
                order = None
            status, out, *_ = shop.run(order)
            print(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "order": order if status != 400 else "refused", "status": status}), flush=True)
            self.answer(status, out)

        def log_message(self, *_) -> None:
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Control)


if __name__ == "__main__":
    s = server(os.environ.get("AEGIS_DEMO_CONTROL_TOKEN", ""), Shop())
    print(f"The agent of the test shop listens on http://127.0.0.1:{PORT}. It can restart {', '.join(SERVICES)}, and take a release of {', '.join(RELEASED)} back", flush=True)
    s.serve_forever()
