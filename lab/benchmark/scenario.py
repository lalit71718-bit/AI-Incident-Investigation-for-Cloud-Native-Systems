"""Checks a benchmark scenario and works out which services a fault must affect. Standard library only. No scoring rule of AEGIS is in here.

    python lab/benchmark/scenario.py my-variants/*.json"""
import json
import re
import sys

KINDS = {"slow": "slow", "errors": "errors", "down": "not reachable", "cpu": "cpu", "memory": "memory"}  # fault: name of the failure in the answer
SIGNALS = {"slow": "latency", "errors": "errors", "down": "health", "cpu": "cpu", "memory": "memory"}
ANSWERS = ("suspected cause", "no fault found", "insufficient evidence")
NAME = re.compile(r"[a-z][a-z0-9-]{1,38}[a-z0-9]")
DATABASE = re.compile(r"db:[a-z]{3,20}")


def is_db(name: str) -> bool:
    return name.startswith("db:")


def walk(tree: dict, above: tuple = ()):
    """Every service of a route with the services above it, the nearest one last."""
    for name, below in tree.items():
        yield name, above
        yield from walk(below, (*above, name))


def reaches_requests(f: dict) -> bool:
    """High CPU or memory alone is an anomaly without an effect on requests."""
    return f["kind"] in ("slow", "errors", "down") or (f["kind"] == "cpu" and f.get("extra_ms", 0) > 0)


def impact(s: dict, f: dict) -> tuple[list, list]:
    """Who calls the faulty service (direct) and who is above those callers (indirect), over all routes the fault touches."""
    direct, indirect = set(), set()
    for route, r in s["routes"].items():
        if f.get("route") in (None, route):
            for name, above in walk(r["tree"]):
                if name == f["service"] and above:
                    direct.add(above[-1])
                    indirect.update(above[:-1])
    return sorted(direct), sorted(indirect - direct)


def expected(s: dict) -> dict:
    """The answer that follows from what was injected. It uses the injected faults only, never the telemetry."""
    faults, causes, touched = s["faults"], [], set()
    for f in faults:
        if s["enough_data"] and reaches_requests(f):
            d, i = impact(s, f)
            causes.append({"service": f["service"], "failure": KINDS[f["kind"]], "direct": d, "indirect": i})
            touched |= {f["service"], *d, *i}
    everyone = {n for r in s["routes"].values() for n, _ in walk(r["tree"])}
    ends = [f["to_s"] for f in faults if f["to_s"] < s["incident_s"]]
    return {"answer": "suspected cause" if causes else "insufficient evidence" if faults or not s["enough_data"] else "no fault found",
            "observed": [{"service": f["service"], "signal": "database" if is_db(f["service"]) else SIGNALS[f["kind"]]} for f in faults] if s["enough_data"] else [],
            "causes": causes, "unaffected": sorted(everyone - touched - {f["service"] for f in faults}) if s["enough_data"] else [],
            "recovery_s": max(ends) if causes and ends and len(ends) == len(faults) else None}


def problems(s) -> list[str]:
    """Everything that is wrong with a scenario, in plain words. An empty list means that it can be used."""
    out = []

    def need(ok, text):
        if not ok:
            out.append(text)
        return ok

    def number(x, low, high):
        return isinstance(x, (int, float)) and not isinstance(x, bool) and low <= x <= high

    keys = {"id", "title", "based_on", "before_s", "incident_s", "enough_data", "own_ms", "routes", "faults", "noise", "gaps", "expected"}
    if not need(isinstance(s, dict) and set(s) <= keys | {"live", "note"} and keys <= set(s), f"needs exactly these fields: {', '.join(sorted(keys))} (and, if wanted, note)"):
        return out
    need(isinstance(s["id"], str) and re.fullmatch(r"[A-Za-z0-9-]{2,40}", s["id"]), "id: 2 to 40 letters, digits or -")
    need(isinstance(s["title"], str) and 0 < len(s["title"]) <= 120, "title: 1 to 120 characters")
    need(s["based_on"] in range(1, 11), "based_on: number of the scenario, 1 to 10")
    need(number(s["before_s"], 1500, 7200), "before_s: 1500 to 7200 (25 minutes are needed for the comparison)")
    need(number(s["incident_s"], 60, 3600), "incident_s: 60 to 3600")
    need(isinstance(s["enough_data"], bool), "enough_data: true or false")
    if not need(isinstance(s["routes"], dict) and 1 <= len(s["routes"]) <= 3, "routes: 1 to 3"):
        return out
    names, callers = set(), {}

    def tree_ok(tree, depth=0):
        if not isinstance(tree, dict) or depth > 6:
            return False
        for n, below in tree.items():
            if not (isinstance(n, str) and (NAME.fullmatch(n) or DATABASE.fullmatch(n))) or (is_db(n) and (below or depth == 0)) or not tree_ok(below, depth + 1):
                return False
        return True

    for path, r in s["routes"].items():
        if not need(re.fullmatch(r"/[a-z-]{1,30}", path) and isinstance(r, dict) and set(r) == {"every_s", "tree"} and number(r["every_s"], 0.5, 600), f"route {path}: needs every_s (0.5 to 600) and tree"):
            return out
        if not need(tree_ok(r["tree"]) and len(r["tree"]) == 1, f"route {path}: the tree needs one entry service, valid names, and databases (db:name) only at the end"):
            return out
        for n, above in walk(r["tree"]):
            names.add(n)
            need(n not in above, f"{n} calls itself")
            if is_db(n):
                callers.setdefault(n, set()).add(above[-1])
    need(all(len(c) == 1 for c in callers.values()), "one database can have only one caller: use another database name for the second one")
    need(len(names) <= 20, "at most 20 services")
    need(isinstance(s["own_ms"], dict) and set(s["own_ms"]) == names and all(number(v, 0.2, 3000) for v in s["own_ms"].values()), "own_ms: a normal time of 0.2 to 3000 ms for every service and database, and for nothing else")
    if not need(isinstance(s["faults"], list) and len(s["faults"]) <= 3, "faults: a list of at most 3"):
        return out
    for f in s["faults"]:
        if not need(isinstance(f, dict) and {"service", "kind", "from_s", "to_s"} <= set(f) <= {"service", "kind", "from_s", "to_s", "share", "extra_ms", "level", "route"}, "fault: needs service, kind, from_s, to_s; allowed are also share, extra_ms, level, route"):
            return out
        ok = need(f["kind"] in KINDS and f["service"] in names, f"fault: unknown kind or service {f['service']}")
        need(ok and not (is_db(f["service"]) and f["kind"] in ("cpu", "memory")), "a database cannot have a cpu or memory fault: nothing would measure it")
        need(f["kind"] != "down" or all(f["service"] not in r["tree"] for r in s["routes"].values()), "the first service of a route cannot be down: nobody inside would notice it")
        need(number(f["from_s"], -600, s["incident_s"]) and number(f["to_s"], -600, s["incident_s"]) and f["from_s"] < f["to_s"], "fault: from_s before to_s, both between -600 and incident_s")
        need(number(f.get("share", 1), 0.02, 1), "share: 0.02 to 1")
        need(number(f.get("extra_ms", 0), 0, 9000), "extra_ms: 0 to 9000")
        need(f["kind"] != "slow" or f.get("extra_ms", 0) > 0, "a slow fault needs extra_ms")
        need((f["kind"] in ("cpu", "memory")) == ("level" in f), "level belongs to cpu (cores) and memory (share of the limit), and is needed there")
        need(number(f.get("level", 0.5), 0, 1 if f["kind"] == "memory" else 16), "level: cpu 0 to 16 cores, memory 0 to 1")
        need(f.get("route") is None or (f["route"] in s["routes"] and f["kind"] in ("slow", "errors")), "route: only for slow and errors, and it must exist")
    need(isinstance(s["noise"], dict) and set(s["noise"]) <= {"client_errors", "slow_requests", "warnings"} and all(number(v, 0, 0.5) for v in s["noise"].values()), "noise: client_errors, slow_requests, warnings, each 0 to 0.5")
    services = {n for n in names if not is_db(n)}
    need(isinstance(s["gaps"], list) and all(isinstance(g, dict) and set(g) == {"service", "data", "from_s", "to_s"} and g["service"] in services and g["data"] in ("logs", "metrics", "traces")
         and number(g["from_s"], -7200, s["incident_s"]) and number(g["to_s"], -7200, s["incident_s"]) for g in s["gaps"]), "gaps: service, data (logs, metrics, traces), from_s, to_s")
    if not out:
        want = expected(s)
        need(s["expected"] == want, "expected: does not fit to the faults. It follows from them and must be: " + json.dumps(want))
    return out


if __name__ == "__main__":
    bad = 0
    for path in sys.argv[1:]:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        for s in data["scenarios"] if isinstance(data, dict) and "scenarios" in data else [data]:
            p = problems(s)
            bad += bool(p)
            print(path, s.get("id") if isinstance(s, dict) else "", "OK" if not p else "NOT USABLE\n  - " + "\n  - ".join(p))
    sys.exit(bool(bad) or not sys.argv[1:])
