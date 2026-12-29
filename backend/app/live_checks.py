"""Live checks: AEGIS opens a company's public address every minute, as a visitor would, and opens an incident when it stops answering.

- Three failures in a row open an incident, two good answers in a row end the trouble. A site that goes up and down within an hour stays one incident.
- The address comes from a customer, so it could point into our own network. It is resolved here, only public addresses are allowed, and the
  connection goes to exactly the address that was checked (a second lookup could give another one). Redirects are not followed.
- Results are kept in memory; only a change is written. A check every minute would otherwise keep a serverless database awake all day.
  This matches one running server (guard.py). While two servers overlap during a release, the database lets only one of them open the incident.
- While a free server sleeps nothing is checked. The page shows the time of the last check."""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx
from starlette.concurrency import run_in_threadpool

from . import alerts, db, repo, urgent
from .core import parse_telemetry_text, redact, redact_items
from .investigate import investigate

log = logging.getLogger("aegis.live")
EVERY_S, FIRST_S, TIMEOUT_S, TOTAL_S = 60, 5, 10, 15
FAILS, GOOD, SAME_INCIDENT = 3, 2, "1 hour"
MAX_PER_COMPANY, MAX_ALL = 5, 200
CONTROL = "https://api.brevo.com/"  # answers when our own connection works; otherwise the fault is ours and nobody is alarmed
ACTOR = "AEGIS live check"


class Refused(ValueError):
    """An address that AEGIS does not open. The text is for the person."""


def clean_url(value) -> str:
    text = value.strip() if isinstance(value, str) else ""
    try:
        u = urlsplit(text)
        host, port = (u.hostname or "").encode("idna").decode().lower(), u.port
    except (ValueError, UnicodeError):
        raise Refused("Enter a full address, for example https://shop.example.com/health.") from None
    if u.scheme not in ("http", "https") or not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", host) or len(text) > 300 or not re.fullmatch(r"[\x21-\x7e]*", u.path):
        raise Refused("Enter a full address, for example https://shop.example.com/health.")
    if u.username or u.password or u.query or u.fragment or "?" in text:
        raise Refused("Use an address without a password and without a part after ? or #, because it is shown to your company.")
    if port not in (None, 80, 443):
        raise Refused("Only the usual web ports (80 and 443) can be checked.")
    return f"{u.scheme}://{host}{f':{port}' if port else ''}{u.path or '/'}"


async def public_ip(host: str) -> str:
    """IPv4 only: some IPv6 ranges are translated into private addresses."""
    try:
        found = {a[4][0] for a in await asyncio.get_running_loop().getaddrinfo(host, None, family=socket.AF_INET, type=socket.SOCK_STREAM)}
    except (socket.gaierror, UnicodeError):
        raise Refused("The name was not found (DNS)") from None
    if not found or not all((ip := ipaddress.ip_address(a)).is_global and not ip.is_multicast for a in found):
        raise Refused("The address is not public")
    return sorted(found)[0]


@dataclass
class Result:
    ok: bool
    ms: int
    said: str
    at: datetime


async def open_address(url: str) -> int:
    """The status of the answer. The body is not read."""
    u = urlsplit(url)
    ip = await public_ip(u.hostname)
    target = f"{u.scheme}://{ip}{f':{u.port}' if u.port else ''}{u.path}"
    async with httpx.AsyncClient(timeout=TIMEOUT_S, trust_env=False, follow_redirects=False) as c:
        async with c.stream("GET", target, headers={"host": u.netloc, "user-agent": "AEGIS-live-check", "accept": "*/*"}, extensions={"sni_hostname": u.hostname}) as r:
            return r.status_code


async def probe(url: str) -> Result:
    start, at = time.monotonic(), datetime.now(timezone.utc)
    try:
        status = await asyncio.wait_for(open_address(url), TOTAL_S)
        ok, said = status < 400, f"HTTP {status}"
    except Refused as e:
        ok, said = False, str(e)
    except (asyncio.TimeoutError, httpx.TimeoutException):
        ok, said = False, "No answer in time"
    except httpx.HTTPError as e:
        ok, said = False, "The certificate is not valid" if "CERTIFICATE" in str(e).upper() else "The connection failed"
    return Result(ok, round((time.monotonic() - start) * 1000), said, at)


@dataclass
class Check:
    id: str
    org: str
    name: str
    url: str
    down: bool
    fails: int = 0
    good: int = 0
    recent: deque = field(default_factory=lambda: deque(maxlen=20))


_checks: dict[str, Check] = {}
_stale = True
_wake: asyncio.Event | None = None


def changed() -> None:
    """After a check was added or removed. Called on the event loop."""
    global _stale
    _stale = True
    if _wake:
        _wake.set()


def last(check_id: str) -> Result | None:
    c = _checks.get(check_id)
    return c.recent[-1] if c and c.recent else None


def _load() -> None:
    global _stale
    _stale = False
    try:
        with db.read() as conn:
            rows = conn.execute("SELECT l.id,l.org_id,l.name,l.url,l.state FROM live_checks l JOIN organizations o ON o.id=l.org_id WHERE o.closed_at IS NULL ORDER BY l.created_at LIMIT %s", (MAX_ALL,)).fetchall()
    except Exception:
        _stale = True
        raise
    old = dict(_checks)
    _checks.clear()
    for r in rows:
        i = str(r["id"])
        _checks[i] = old.get(i) or Check(i, str(r["org_id"]), r["name"], r["url"], r["state"] == "down")


def _service(name: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", name.lower()).strip("-.") or "website"


def _evidence(c: Check) -> list[dict]:
    svc, lines = _service(c.name), []
    for r in c.recent:
        t = f"{r.at:%H:%M:%S}"
        lines.append(f"{t} [log] {svc}: ERROR live check failed: {r.said}" if not r.ok else f"{t} [span] {svc}: live check answered {r.said} in ms = {r.ms}")
    return redact_items(parse_telemetry_text("\n".join(lines))[0])


def _open(c: Check) -> tuple[str, str] | None:
    """The new incident and its title, or None when another server was faster or the trouble belongs to the last incident."""
    said, start = c.recent[-1].said, c.recent[-min(c.fails, len(c.recent))].at
    title = redact(f"{c.name} does not answer: {said}")[:120]
    inc = {"id": f"live-{uuid.uuid4().hex[:16]}", "title": title, "window": f"from {start:%Y-%m-%d %H:%M} UTC", "alerts": [redact(f"{_service(c.name)}: live check failed {c.fails} times in a row - {said}")[:200], redact(f"Address: {c.url}")[:200]],
           "telemetry": _evidence(c), "note": "Opened by a live check of AEGIS; no ground truth."}
    with db.connect() as conn:
        row = conn.execute("UPDATE live_checks SET state='down', changed_at=now() WHERE id=%s AND state='up' RETURNING incident_id, opened_at > now() - %s::interval AS same", (c.id, SAME_INCIDENT)).fetchone()
        if not row:
            return None
        if row["incident_id"] and row["same"]:
            repo.add_audit(conn, c.org, row["incident_id"], "live_check_failed", f"{c.name} stopped answering again: {said}", actor=ACTOR)
            return None
        repo.save_incident(conn, inc, "submitted", provenance={"origin": "AEGIS live check", "severity": "critical"}, org_id=c.org)
        conn.execute("UPDATE live_checks SET incident_id=%s, opened_at=now() WHERE id=%s", (inc["id"], c.id))
        repo.add_audit(conn, c.org, inc["id"], "incident_submitted", f"Opened by the live check of {c.name}: {said}", actor=ACTOR)
    try:
        result = investigate(inc, allow_gemini=False)  # fixed rules only: nothing leaves the server and it costs nothing
        result["note"] = "First look by AEGIS itself, with fixed rules and without an AI model. It knows only what the live check saw from outside."
        for x in result["steps"]:
            if x["name"] == "Offline analysis":
                x["detail"] = "rule-based scoring (no model call)"
        with db.connect() as conn:
            repo.save_investigation(conn, c.org, inc["id"], result)
            repo.add_audit(conn, c.org, inc["id"], "investigation_run", f"Investigation run (offline rules); {len(result['hypotheses'])} hypotheses; retries 0", actor=ACTOR)
    except Exception as e:  # noqa: BLE001  the alarm is more important than the first look
        log.warning("first investigation failed: %s", type(e).__name__)
    return inc["id"], title


def _close(c: Check) -> tuple[str, bool] | None:
    """The incident, and whether people heard of this outage (one that joined an older incident was silent)."""
    with db.connect() as conn:
        row = conn.execute("UPDATE live_checks l SET state='up', changed_at=now() FROM live_checks o WHERE l.id=%s AND o.id=l.id AND l.state='down' RETURNING l.incident_id, l.opened_at >= o.changed_at AS told", (c.id,)).fetchone()
        if not row or not row["incident_id"]:
            return None
        repo.add_audit(conn, c.org, row["incident_id"], "live_check_recovered", f"{c.name} answers again", actor=ACTOR)
    return row["incident_id"], bool(row["told"])


async def step(c: Check, r: Result) -> None:
    c.recent.append(r)
    c.fails, c.good = (0, c.good + 1) if r.ok else (c.fails + 1, 0)
    if not c.down and c.fails >= FAILS:
        try:
            await asyncio.wait_for(open_address(CONTROL), TOTAL_S)
        except Exception:  # noqa: BLE001
            log.warning("live checks: our own connection fails, no incident is opened")
            return
        new = await run_in_threadpool(_open, c)
        c.down = True
        if new:
            since, said = c.recent[-min(c.fails, len(c.recent))].at, c.recent[-1].said
            text = [f"Address: {c.url}", *urgent.lines([f"The website failed {c.fails} checks in a row since {since:%H:%M} UTC."], urgent.website(said), [], urgent.CHECK["website"], [])]
            alerts.later(lambda: alerts.send(c.org, new[0], f"URGENT: The website does not open: {c.name}", text, ask="/investigation"))
    elif c.down and c.good >= GOOD:
        done = await run_in_threadpool(_close, c)
        c.down = False
        if done and done[1]:
            alerts.later(alerts.send, c.org, done[0], f"Working again: {c.name}", [f"Address: {c.url}", f"It answers since {c.recent[-min(c.good, len(c.recent))].at:%H:%M} UTC. The cause is still worth a look."])


async def run_once() -> None:
    if _stale:
        await run_in_threadpool(_load)
    room = asyncio.Semaphore(10)

    async def one(c: Check):
        async with room:
            r = await probe(c.url)
        try:
            await step(c, r)
        except Exception as e:  # noqa: BLE001  one company's trouble must not stop the checks of the others
            log.warning("live check could not be stored: %s", type(e).__name__)

    await asyncio.gather(*(one(c) for c in list(_checks.values())))


async def watch_forever() -> None:
    global _wake, _stale
    _wake, _stale = asyncio.Event(), True
    _checks.clear()
    await asyncio.sleep(FIRST_S)
    while True:
        start = time.monotonic()
        _wake.clear()
        try:
            await run_once()
        except Exception as e:  # noqa: BLE001
            log.warning("live checks: %s", type(e).__name__)
        try:  # a new check is tried at once, but nobody can make the round run more often than every 10 seconds
            await asyncio.wait_for(_wake.wait(), max(1.0, EVERY_S - (time.monotonic() - start)))
            await asyncio.sleep(max(0.0, 10 - (time.monotonic() - start)))
        except asyncio.TimeoutError:
            pass
