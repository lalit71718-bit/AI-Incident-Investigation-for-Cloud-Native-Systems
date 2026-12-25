"""Invented incidents that say how the rules should behave. SYNTHETIC: they are not evidence of accuracy on real faults and are never scored as such.

The service names and the numbers are made up. None is taken from a recorded, known or held-out run. The expected answers were written before the
rules were changed. `python tests/synthetic.py` (in backend/) prints what the offline rules answer for each one; it sends nothing."""
from __future__ import annotations


def _build(rows: list[tuple]) -> list[dict]:
    out = []
    for n, (kind, service, text, *value) in enumerate(rows, 1):
        out.append({"id": f"{kind[0]}{n}", "kind": kind, "service": service, "ts": f"10:{n // 60:02d}:{n % 60:02d}", "text": text, **({"value": value[0]} if value else {})})
    return out


def p95(service: str, normal: float, now: float) -> tuple:
    return ("metric", service, f"p95_latency_ms (normal: {normal})", now)


def errors(service: str, normal: float, now: float) -> tuple:
    return ("metric", service, f"error_rate_per_s (normal: {normal})", now)


def calls(*pairs: tuple) -> list[dict]:
    return [{"from": a, "to": b, "calls": n, "errors": bad, "maxMs": ms} for a, b, n, bad, ms in pairs]


CALM = [p95("shop", 20, 21), p95("orders", 30, 29), p95("stock", 5, 5), errors("shop", 0, 0), errors("orders", 0, 0), ("span", "orders", "POST /orders", 31), ("log", "shop", "INFO request ok")]
NO_FAULT, UNSURE = "no-fault", "insufficient"

# name, expected outcome or the expected cause, telemetry, measured calls
CASES: list[tuple[str, str, list[tuple], list[dict]]] = [
    # ---------- nothing is wrong ----------
    ("healthy: everything normal", NO_FAULT, CALM, []),
    ("healthy: harmless warning", NO_FAULT, [*CALM, ("log", "orders", "WARN cache miss, reading from the database")], []),
    ("healthy: a service that is always slow", NO_FAULT, [*CALM, p95("reports", 4000, 3990), ("span", "reports", "GET /yearly-report", 3990)], []),
    ("healthy: new version, no effect", NO_FAULT, [*CALM, ("event", "orders", "deployed version 42")], []),
    ("healthy: only the monitoring export fails", NO_FAULT, [*CALM, ("log", "stock", "ERROR failed to export traces: exporter timed out"), ("log", "shop", "ERROR metrics export to otel-collector failed")], []),
    ("healthy: information lines with alarming words", NO_FAULT, [*CALM, ("log", "stock", "INFO request timeout is set to 30 s"), ("log", "orders", "INFO exception handler registered")], []),
    ("healthy: memory is always high", NO_FAULT, [*CALM, ("metric", "stock", "memory_percent (normal: 87)", 88)], []),
    ("healthy: faster than normal", NO_FAULT, [*CALM, p95("search", 900, 300), ("span", "search", "GET /search", 310)], []),
    # ---------- too little to say anything ----------
    ("too little: only calm log lines", UNSURE, [("log", "shop", "INFO started"), ("log", "orders", "INFO started")], []),
    ("too little: one metric", UNSURE, [p95("shop", 20, 21)], []),
    ("too little: nothing collected", UNSURE, [], []),
    # ---------- a cause can be found ----------
    ("cause: out of memory, the caller is louder", "rates", [p95("shop", 20, 300), ("event", "rates", "container restarted, reason: OOMKilled"), ("log", "shop", "ERROR upstream rates unavailable"), ("log", "shop", "ERROR upstream rates unavailable, giving up"), ("span", "shop", "GET / [error]", 2900)], []),
    ("cause: fast service 30 times slower", "rates", [p95("rates", 4, 120), p95("reports", 4000, 4010), ("span", "reports", "GET /yearly-report", 4010), ("span", "rates", "GetRate", 118), p95("shop", 20, 22)], []),
    ("cause: failing database, callers fail too", "ledger-db", [("log", "ledger-db", "ERROR disk full"), ("log", "ledger", "ERROR write failed"), ("log", "ledger", "ERROR write failed, retry 2"), ("log", "shop", "ERROR ledger answered 500"), ("log", "shop", "ERROR could not save order"), errors("shop", 0, 3), errors("ledger", 0, 3), errors("ledger-db", 0, 3)],
     calls(("shop", "ledger", 90, 80, 40), ("ledger", "ledger-db", 90, 80, 30))),
    ("cause: slow database, callers wait", "ledger-db", [p95("shop", 40, 4100), p95("ledger", 20, 4050), p95("ledger-db", 5, 4000), ("span", "shop", "POST /pay", 4100), ("span", "ledger", "Save", 4050), ("span", "ledger-db", "INSERT", 4000)],
     calls(("shop", "ledger", 50, 0, 4050), ("ledger", "ledger-db", 50, 0, 4000))),
    ("cause: memory nearly full", "search", [*CALM, ("metric", "search", "memory_percent (normal: 40)", 96), p95("search", 50, 700)], []),
    ("cause: restarts counted by a metric", "stock", [*CALM, ("metric", "stock", "restart_count (normal: 0)", 3), ("log", "orders", "ERROR stock refused the connection"), ("log", "orders", "ERROR stock refused the connection again")], []),
    ("cause: new errors next to a service that always has some", "stock", [errors("gateway", 5, 5.1), ("log", "shop", "INFO request ok"), errors("stock", 0, 0.4), p95("stock", 5, 6), p95("gateway", 30, 31)], []),
    ("cause: a change with errors on the same service", "tax", [*CALM, ("event", "tax", "configuration changed: rate table v7"), ("log", "tax", "ERROR unknown rate"), errors("tax", 0, 2), ("event", "shop", "deployed version 12")], []),
    ("cause: unreachable, so without telemetry of its own", "ledger", [("log", "shop", "ERROR could not save order"), errors("shop", 0, 3), p95("shop", 20, 25), p95("orders", 30, 30)], calls(("shop", "ledger", 60, 60, 5), ("shop", "orders", 60, 0, 30))),
    ("cause: pasted logs without normal values", "ledger", [("log", "ledger", "ERROR cannot open file"), ("log", "ledger", "ERROR cannot open file (2)"), ("log", "shop", "INFO request ok"), ("span", "shop", "POST /pay", 1300)], []),
    ("cause: crash loop because the database refuses", "ledger-db", [("event", "ledger", "container restarted, exit code 1"), ("log", "ledger", "ERROR database refused the connection"), ("log", "ledger-db", "FATAL too many connections"), errors("ledger-db", 0, 6), errors("ledger", 0, 6)], calls(("ledger", "ledger-db", 70, 70, 3))),
    ("cause: the web front itself crashes", "frontend", [*CALM, ("event", "frontend", "container restarted, reason: OOMKilled"), ("log", "frontend", "ERROR JavaScript heap out of memory")], []),
    ("cause: coloured log lines", "tax", [*CALM, ("log", "tax", "\x1b[2m10:00:01\x1b[0m \x1b[31mERROR\x1b[0m no rate for region"), ("log", "tax", "\x1b[2m10:00:02\x1b[0m \x1b[31mERROR\x1b[0m no rate for country")], []),
    ("cause: failing service behind two healthy layers", "stock", [errors("stock", 0, 4), ("log", "stock", "ERROR index corrupt"), p95("shop", 20, 22), p95("orders", 30, 33), ("span", "stock", "GetStock [error]", 6)], calls(("shop", "orders", 80, 0, 33), ("orders", "stock", 80, 40, 6))),
]


# A second, harder batch, written after the rules were changed for the cases above. First try: 5 of 10. The rules were then changed for it as well.
HARDER: list[tuple[str, str, list[tuple], list[dict]]] = [
    ("harder, healthy: planned rolling restart", NO_FAULT, [*CALM, ("event", "orders", "rolling restart finished, 3 of 3 pods restarted")], []),
    ("harder, healthy: one page that does not exist", NO_FAULT, [*CALM, ("span", "shop", "GET /old-page 404 [error]", 4)], []),
    ("harder, healthy: a retry that worked", NO_FAULT, [*CALM, ("log", "orders", "WARN request timed out, retry succeeded")], []),
    ("harder, healthy: structured log lines", NO_FAULT, [*CALM, ("log", "stock", '{"level":"info","error":null,"msg":"done"}')], []),
    ("harder, cause: disk full", "ledger-db", [*CALM, ("metric", "ledger-db", "disk_percent (normal: 60)", 99), ("log", "ledger", "ERROR could not save"), ("log", "ledger", "ERROR could not save order")], []),
    ("harder, cause: growing queue", "mailer", [*CALM, ("metric", "mailer", "queue_length (normal: 3)", 9000)], []),
    ("harder, cause: processor busy", "search", [*CALM, ("metric", "search", "cpu_percent (normal: 20)", 99), p95("shop", 20, 240)], []),
    ("harder, cause: structured error lines", "ledger-db", [*CALM, ("log", "ledger-db", '{"level":"error","msg":"no space left on device"}')], []),
    ("harder, cause: only the caller complains, calls not measured", "stock", [*CALM, ("log", "shop", "ERROR calling stock failed: connection refused"), ("log", "shop", "ERROR calling stock failed: connection refused, retry 2"), ("log", "shop", "ERROR calling stock failed: connection refused, retry 3")], []),
    ("harder, cause: slow at the third layer", "rates", [p95("shop", 30, 235), p95("quotes", 10, 215), p95("rates", 4, 200), ("log", "shop", "INFO request ok")], calls(("shop", "quotes", 40, 0, 215), ("quotes", "rates", 40, 0, 200))),
]

# First try: 5 of 8. The rules were then changed for the three that failed.
UNSEEN: list[tuple[str, str, list[tuple], list[dict]]] = [
    ("unseen, healthy: a little slower on low traffic", NO_FAULT, [*CALM, p95("search", 30, 80)], []),
    ("unseen, healthy: more copies started", NO_FAULT, [*CALM, ("event", "orders", "scaled from 2 to 3 pods")], []),
    ("unseen, healthy: a user typed a wrong password", NO_FAULT, [*CALM, ("log", "shop", "WARN invalid password for user 17")], []),
    ("unseen, cause: expired certificate", "gateway", [*CALM, ("log", "gateway", "ERROR certificate has expired"), ("span", "shop", "POST /pay [error]", 12)], []),
    ("unseen, cause: only failed requests", "tax", [*CALM, ("span", "tax", "GetRate [error]", 3), ("span", "tax", "GetRate [error]", 4), ("span", "tax", "GetRate [error]", 3)], []),
    ("unseen, cause: traffic falls to zero", "shop", [*CALM, ("metric", "shop", "requests_per_s (normal: 200)", 0)], []),
    ("unseen, cause: moderate slowdown", "search", [*CALM, p95("search", 200, 380), ("span", "search", "GET /search", 390)], []),
    ("unseen, cause: slow database and noisy caller, calls measured", "stock-db", [p95("stock-db", 3, 900), p95("stock", 9, 950), ("log", "stock", "ERROR query timed out"), ("log", "stock", "ERROR query timed out again"), ("log", "stock", "ERROR query timed out, giving up")], calls(("stock", "stock-db", 30, 0, 900))),
]

# Written before the rules were changed for the three gaps of UNSEEN, and tried once afterwards: 10 of 10 (8 before). The healthy ones are what such a change could spoil.
UNSEEN_2: list[tuple[str, str, list[tuple], list[dict]]] = [
    ("second, healthy: quieter than usual", NO_FAULT, [*CALM, ("metric", "shop", "requests_per_s (normal: 200)", 60)], []),
    ("second, healthy: a rarely used service gets no requests", NO_FAULT, [*CALM, ("metric", "reports", "requests_per_s (normal: 0.2)", 0)], []),
    ("second, healthy: errors fall to zero", NO_FAULT, [*CALM, ("metric", "shop", "failed_requests_per_s (normal: 40)", 0)], []),
    ("second, healthy: usual variation of a slow service", NO_FAULT, [*CALM, p95("reports", 900, 1150), ("span", "reports", "GET /weekly-report", 1150)], []),
    ("second, healthy: usual variation of a normal service", NO_FAULT, [*CALM, p95("search", 200, 270)], []),
    ("second, cause: traffic stops behind a crashed gateway", "gateway", [*CALM, ("event", "gateway", "container exited with code 1"), ("metric", "tax", "requests_per_s (normal: 90)", 0), ("metric", "stock", "requests_per_s (normal: 80)", 0)], []),
    ("second, cause: throughput collapses", "mailer", [*CALM, ("metric", "mailer", "throughput_per_min (normal: 600)", 5)], []),
    ("second, cause: moderate slowdown passed on to the caller", "tax", [p95("shop", 260, 440), p95("tax", 180, 360), ("log", "shop", "INFO request ok")], calls(("shop", "tax", 50, 0, 360))),
    ("second, cause: caller with a bug of its own, slightly slow dependency", "ledger", [p95("ledger-db", 100, 210), ("log", "ledger", "ERROR null pointer in rounding"), ("log", "ledger", "ERROR null pointer in rounding (2)"), ("log", "ledger", "ERROR null pointer in rounding (3)"), errors("ledger", 0, 5)], calls(("ledger", "ledger-db", 50, 0, 210))),
    ("second, cause: two callers time out on one queue", "queue", [p95("queue", 5, 700), ("log", "shop", "ERROR request timed out"), ("log", "shop", "ERROR request timed out (2)"), ("log", "mailer", "ERROR deadline exceeded"), ("log", "mailer", "ERROR deadline exceeded (2)")], calls(("shop", "queue", 40, 0, 700), ("mailer", "queue", 40, 0, 700))),
]


def incident(case: tuple) -> dict:
    _, _, rows, deps = case
    return {"id": "synthetic", "title": "synthetic", "window": "10:00-10:05", "alerts": ["Users report a problem"], "telemetry": _build(rows), "dependencies": deps}


def answer(result: dict) -> str:
    """The outcome in one word: the first named service, or that there is no fault or too little evidence."""
    return result["hypotheses"][0]["service"] if result["hypotheses"] else result.get("outcome") or "empty list"


if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from app.investigate import investigate

    for title, cases in (("first batch", CASES), ("harder batch", HARDER), ("unseen batch", UNSEEN), ("second unseen batch", UNSEEN_2)):
        right = 0
        for case in cases:
            r = investigate(incident(case), allow_gemini=False)
            got = answer(r)
            right += got == case[1]
            print(f"{'ok ' if got == case[1] else 'NO '} {case[0]:62} expected {case[1]:12} got {got} {[h['service'] + ':' + h['confidence'] for h in r['hypotheses']]}")
        print(f"SYNTHETIC, {title}, offline rules: {right} of {len(cases)} as intended")
