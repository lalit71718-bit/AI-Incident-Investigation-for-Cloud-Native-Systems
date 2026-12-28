"""The whole way from an incident to a checked recovery, with the test shop, through the normal API of AEGIS. Needs httpx and Docker. See README.md.

    python lab/remediation_demo.py setup            once: a company with two people and a telemetry connection; writes lab/.env.remediation
    python lab/remediation_demo.py orders           normal orders until it is stopped; at least 25 minutes before the fault
    python lab/remediation_demo.py fault            a fault that stays until the service is restarted, for a demo by hand in the browser
    python lab/remediation_demo.py fault --clear    ends it
    python lab/remediation_demo.py run              fault, investigation, approval, dry run, restart, recovery check and report; about 15 minutes
    python lab/remediation_demo.py run --scenario S the same with another end:
        recovered      the restart ends the fault (without --scenario)
        partly         the fault returns after the restart, but with a third of the failures
        not-recovered  the fault returns as it was, like a broken release does; also --comes-back
        insufficient   the telemetry stops right after the restart, so nobody can know

AEGIS is told only when and where something was wrong. The names of the fault and of the service stay in this script."""
import argparse
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

import control

HERE = Path(__file__).resolve().parent
KEEP, FILES = HERE / ".env.remediation", [x for f in ("compose.yaml", "compose.faults.yaml", "compose.remediation.yaml") for x in ("-f", str(HERE / f))]
AEGIS, SHOP = os.environ.get("AEGIS_URL", "http://localhost:8000"), "http://localhost:8088"
FAULT = {"kind": "errors", "share": 0.6, "seconds": 1800}
SCENARIOS = {  # name: (the result that AEGIS must give, the fault that returns after the restart)
    "recovered": ("recovered", None),
    "partly": ("partially recovered", FAULT | {"share": 0.2}),
    "not-recovered": ("not recovered", FAULT),
    "insufficient": ("insufficient evidence", None),
}


def settings() -> dict:
    if not KEEP.exists():
        sys.exit("Run `python lab/remediation_demo.py setup` first.")
    return dict(line.split("=", 1) for line in KEEP.read_text(encoding="utf8").splitlines() if "=" in line)


class Person:
    def __init__(self, email: str, password: str, name: str | None = None):
        self.web = httpx.Client(base_url=AEGIS, trust_env=False, timeout=120)
        self.call("/api/auth/signup" if name else "/api/auth/login", {"email": email, "password": password} | ({"name": name} if name else {}))

    def call(self, path: str, body: dict | None = None, ok: bool = True):
        r = self.web.get(path) if body is None else self.web.post(path, json=body)
        if ok and r.status_code >= 300:
            sys.exit(f"AEGIS answered {r.status_code} for {path}: {r.text[:400]}")
        return r.json() if ok else r


def setup() -> None:
    if KEEP.exists():
        sys.exit(f"{KEEP} exists already. Delete it to start with a new company.")
    tag, password = secrets.token_hex(3), secrets.token_urlsafe(12)
    owner, dev = f"owner-{tag}@example.com", f"developer-{tag}@example.com"
    boss = Person(owner, password, "Olga Owner")
    org = boss.call("/api/orgs", {"name": f"Test shop {tag}"})["org"]["id"]
    key = boss.call("/api/telemetry/connections", {"name": "Test shop", "environment": "lab", "source": "synthetic"})["key"]
    token = boss.call("/api/orgs/invitations", {"email": dev, "role": "developer"})["token"]
    Person(dev, password, "Dan Developer").call("/api/invitations/accept", {"token": token})
    rows = {"AEGIS_CONNECTION_KEY": key, "AEGIS_DEMO_CONTROL_URL": f"http://127.0.0.1:{control.PORT}", "AEGIS_DEMO_CONTROL_TOKEN": secrets.token_urlsafe(32), "AEGIS_DEMO_CONTROL_ORG": org, "AEGIS_DEMO_CONTROL_ENVIRONMENT": "lab",
            "DEMO_OWNER": owner, "DEMO_DEVELOPER": dev, "DEMO_PASSWORD": password}
    KEEP.touch(mode=0o600)
    KEEP.write_text("".join(f"{k}={v}\n" for k, v in rows.items()), encoding="utf8")
    print(f"Ready. The settings and the two test logins are in {KEEP}, which git ignores.")


def order(n: int) -> int:
    try:
        path, body = ("/stock", {"item": "pen"}) if n % 3 == 2 else ("/orders", {"item": "book", "card": "ok"})
        return httpx.post(SHOP + path, json=body, trust_env=False, timeout=15).status_code
    except httpx.HTTPError:
        return 0


def orders(per_second: float = 2.0) -> None:
    from concurrent.futures import ThreadPoolExecutor

    n, seen = 0, {}
    with ThreadPoolExecutor(20) as pool:
        def one(i):
            s = order(i)
            seen[s] = seen.get(s, 0) + 1
        while True:
            pool.submit(one, n)
            n += 1
            if n % 240 == 0:
                print(datetime.now(timezone.utc).strftime("%H:%M:%S"), dict(sorted(seen.items())), flush=True)
                seen.clear()
            time.sleep(1 / per_second)


def compose(*args: str) -> None:
    env = {"AEGIS_CONNECTION_KEY": "not-needed-here", **os.environ}
    r = subprocess.run(["docker", "compose", *FILES, *args], env=env, capture_output=True, text=True, timeout=60)
    if r.returncode:
        sys.exit((r.stderr or r.stdout).strip()[-400:])


def tell(service: str, what: dict) -> None:
    compose("exec", "-T", service, "python", "faults.py", json.dumps(what))


def comes_back(service: str, fault: dict, stop: threading.Event) -> None:
    """The cause is not in the memory of the service, so a restart does not end it."""
    first = control.container(service)["startedAt"]
    while not stop.wait(1):
        c = control.container(service)
        if c and c["startedAt"] != first and c["health"] == "healthy":
            tell(service, fault)
            first = c["startedAt"]


def say(what: str) -> None:
    print(f"{datetime.now(timezone.utc):%H:%M:%S}  {what}", flush=True)


def run(service: str, scenario: str, minutes: float, out: Path, since: datetime | None) -> str:
    s, back, silent = settings(), SCENARIOS[scenario][1], scenario == "insufficient"
    boss, dev = Person(s["DEMO_OWNER"], s["DEMO_PASSWORD"]), Person(s["DEMO_DEVELOPER"], s["DEMO_PASSWORD"])
    stop, start = threading.Event(), since or datetime.now(timezone.utc)
    if back:
        threading.Thread(target=comes_back, args=(service, back, stop), daemon=True).start()
    if not since:
        tell(service, FAULT)
    minutes = max(0.0, minutes - (datetime.now(timezone.utc) - start).total_seconds() / 60)
    say(f"The fault is active. Waiting {minutes:.1f} minutes")
    try:
        time.sleep(minutes * 60)
        iid = dev.call("/api/incidents", {"title": "Customers cannot order", "alerts": "api-gateway: many orders fail", "telemetryScope": {"start": (start - timedelta(seconds=5)).isoformat(), "end": None, "environment": "lab", "source": "synthetic"}})["incident"]["id"]
        done = dev.call("/api/investigate", {"incidentId": iid})
        if not done["hypotheses"]:
            sys.exit(f"The investigation named no cause: {done['analysis']['reason']}")
        say(f"Incident {iid}. Investigation {done['investigationId']}: {done['hypotheses'][0]['title']}")
        boss.call("/api/decisions", {"incidentId": iid, "action": "confirm", "hypothesisIndex": 0, "investigationId": done["investigationId"]})
        base = f"/api/incidents/{iid}/remediation"
        rec = next(r for r in dev.call(base)["recommendations"] if r["action"]["id"] == "restart-service" and r["hypothesisIndex"] == 0)
        say(f"Recommended: {rec['action']['name']} {rec['target']}, strength {rec['strength']}, risk {rec['risk']['level']}")
        q = dev.call(base, {"recommendationSha256": rec["sha256"]})
        one = f"{base}/{q['id']}"
        no = dev.call(f"{one}/decision", {"decision": "approve", "reason": "I try it myself", "revision": q["revision"]}, ok=False)
        say(f"The developer tries to approve: {no.status_code} {no.json()['error']}")
        no = boss.call(f"{one}/execute", {"revision": q["revision"], "confirm": rec["target"]}, ok=False)
        say(f"The owner tries to execute without an approval: {no.status_code} {no.json()['error']}")
        q = boss.call(f"{one}/decision", {"decision": "approve", "reason": "The evidence names one service, and a restart is short", "revision": q["revision"]})
        say(f"Approved by {q['decidedBy']}")
        q = dev.call(f"{one}/dry-run", {})
        for c in q["dryRuns"][-1]["result"]["conditions"]:
            say(f"  dry run: {'ok ' if c['ok'] else 'NOT MET'} {c['text']}: {c['detail']}")
        q = boss.call(f"{one}/execute", {"revision": q["revision"], "confirm": rec["target"]})
        x = q["execution"]
        say(f"Execution: {x['state']} {x['error'] or ''} {json.dumps(x['result'].get('answer'))}")
        if silent:
            compose("stop", "--timeout", "2", "collector")
            say("The collector is stopped: no telemetry reaches AEGIS any more")
        early = dev.call(f"{one}/recovery", {}, ok=False)
        say(f"Recovery check at once: {early.status_code} {early.json()['error']}")
        time.sleep(int(early.headers.get("retry-after", 330)) + 2)
        q = dev.call(f"{one}/recovery", {})
    finally:
        stop.set()
        if silent:
            compose("start", "collector")
    v = q["verifications"][-1]
    say(f"Recovery check: {v['verdict'].upper()}. {v['content']['reason']}")
    out.mkdir(parents=True, exist_ok=True)
    name = v["verdict"].replace(" ", "-")
    (out / f"{name}.json").write_text(json.dumps(dev.call(f"{one}/report"), indent=1, ensure_ascii=False), encoding="utf8")
    (out / f"{name}.md").write_text(dev.call(f"{one}/report?format=md", ok=False).text, encoding="utf8")
    say(f"Report: {out / name}.md")
    if back:
        tell(service, {"stop": True})
    return v["verdict"]


def main() -> None:
    p = argparse.ArgumentParser(description="The remediation demo with the test shop.")
    p.add_argument("what", choices=("setup", "orders", "fault", "run"))
    p.add_argument("--service", choices=control.SERVICES, default="payment-service")
    p.add_argument("--clear", action="store_true")
    p.add_argument("--scenario", choices=SCENARIOS, default="recovered")
    p.add_argument("--comes-back", dest="scenario", action="store_const", const="not-recovered")
    p.add_argument("--minutes", type=float, default=6)
    p.add_argument("--since", type=datetime.fromisoformat, help="the fault is active already, since this time (with time zone)")
    p.add_argument("--out", type=Path, default=HERE / "remediation-results")
    a = p.parse_args()
    if a.what == "setup":
        setup()
    elif a.what == "orders":
        orders()
    elif a.what == "fault":
        tell(a.service, {"stop": True} if a.clear else FAULT)
        print("The shop is normal again." if a.clear else "The fault is active until the service is restarted, at most 30 minutes.")
    else:
        want = SCENARIOS[a.scenario][0]
        got = run(a.service, a.scenario, a.minutes, a.out, a.since)
        sys.exit(0 if got == want else f"Expected: {want}. Got: {got}")


if __name__ == "__main__":
    main()
