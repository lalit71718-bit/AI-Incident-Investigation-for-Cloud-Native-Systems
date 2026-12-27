"""One investigation of stored telemetry, from the first check to the saved result.

This version reads the telemetry, says what is there and what is missing, and saves that. It does NOT look for a cause yet, and says so.
It never calls a model."""
from __future__ import annotations

import logging
import threading
import time
import traceback
import uuid
from typing import Callable

import psycopg
from psycopg_pool import PoolTimeout

from .. import db, repo
from . import content, leases, retrieval, scope, snapshots
from .errors import RunError
from .evidence import EvidenceSet

log = logging.getLogger("aegis.investigation")

RUN_S, WAIT_S = 30, 10
_turn = threading.BoundedSemaphore(1)  # protects the memory of this one process, so it is not shared
_line = threading.BoundedSemaphore(4)  # those waiting for it; more are told at once that AEGIS is busy

NO_CAUSE_YET = "The telemetry was read and saved as evidence. AEGIS does not search it for a cause yet."
NOTHING = "No telemetry is stored for this environment, kind of data and time window."


class Run:
    def __init__(self, ctx, incident: dict):
        self.ctx, self.incident, self.control = ctx, incident, retrieval.Control(RUN_S + WAIT_S)
        self.org, self.id = ctx.org_id, incident["id"]
        self.saved = False

    def stop(self) -> None:
        """The person closed the page: the running query is cancelled and the lease is given back at once."""
        self.control.stop()

    def work(self, admitted: Callable[[], None] = lambda: None, on_step: Callable[[dict], None] | None = None) -> dict:
        """Raises RunError with a message for the person, or Stopped. Everything taken is given back in every case."""
        try:
            self._before()
            self._wait()
            try:
                token = leases.take(self.org, self.id)
                self.control.ends = time.monotonic() + RUN_S
                try:
                    admitted()
                    return self._run(token, on_step or (lambda s: None))
                finally:
                    if not self.saved:  # saving already ended the lease
                        self._release(token)
            finally:
                _turn.release()
        except (RunError, retrieval.Stopped):
            raise
        except (psycopg.OperationalError, psycopg.InterfaceError, PoolTimeout):
            raise self._unavailable() from None
        except Exception as e:
            raise self._unexpected(e) from None

    # ---------- before ----------
    def _before(self) -> None:
        """What can be refused without using up one of the hourly runs."""
        with db.read() as conn:
            scope.build(self.org, self.incident["scope"], conn.execute("SELECT now() AS at").fetchone()["at"])
            full = None
            try:
                snapshots.check_room(conn, self.org)
            except RunError as e:
                full = e
        if full:
            self._audit("investigation_refused", f"Telemetry investigation refused: {full.message}")
            raise full
        leases.refuse_if_running(self.org, self.id)

    def _wait(self) -> None:
        busy = RunError(503, "busy", "AEGIS is busy with another investigation. Please try again in a moment.", retryAfter=WAIT_S)
        if not _line.acquire(blocking=False):
            raise busy
        try:
            ends = time.monotonic() + WAIT_S
            while not self.control.stopped and time.monotonic() < ends:
                if _turn.acquire(timeout=0.25):
                    if not self.control.stopped:
                        return
                    _turn.release()
        finally:
            _line.release()
        raise retrieval.Stopped if self.control.stopped else busy

    # ---------- the run ----------
    def _run(self, token: str, on_step) -> dict:
        started = time.monotonic()
        steps: list[dict] = []

        def push(name: str, detail: str) -> None:
            steps.append({"name": name, "detail": detail})
            on_step(steps[-1])

        try:
            push("Telemetry scope", f"{self.incident['scope']['environment']}, {self.incident['scope']['source']} data; company from the signed-in session")
            e = retrieval.read(self.org, self.incident["scope"], self.control)
            self.control.check()
            for step in _steps(e):
                push(*step)
            result = _result(e, steps, started)
            saved = self._save(token, e, result)
            return {**result, **saved}
        except retrieval.Stopped:
            self._failed("the page was closed")
            raise
        except RunError as err:
            if err.code == "snapshot_storage_full":
                self._audit("investigation_refused", f"Telemetry investigation not saved: {err.message}")
            else:
                self._failed(err.message)
            raise
        except (psycopg.OperationalError, psycopg.InterfaceError, PoolTimeout):
            self._failed("the storage was not available")
            raise
        except Exception as err:
            e2 = self._unexpected(err)
            self._failed(f"unexpected error {e2.extra['errorId']}")
            raise e2 from None

    def _save(self, token: str, e: EvidenceSet, result: dict) -> dict:
        """Investigation, snapshot, audit entry and the end of the lease: all or nothing."""
        self.control.check()
        with db.connect() as conn:
            conn.execute("SET LOCAL lock_timeout = '10s'")
            leases.hold(conn, self.org, self.id, token)
            iid = repo.save_investigation(conn, self.org, self.id, result)
            shot = snapshots.save(conn, self.org, self.id, iid, content.ENGINE, e.scope.read_at, content.build(e, self.incident, {k: result[k] for k in ("mode", "outcome", "outcomeReason", "hypotheses", "steps")}))
            repo.add_audit(conn, self.org, self.id, "investigation_run", f"Telemetry investigation run ({content.ENGINE}); {e.records} records read; no cause searched; evidence SHA-256 {shot['sha256'][:16]}", actor=self.ctx.email)
            conn.execute("DELETE FROM run_leases WHERE incident_id=%s AND org_id=%s AND token=%s", (self.id, self.org, token))
        self.saved = True
        return {"investigationId": iid, "snapshot": shot}

    # ---------- after ----------
    def _release(self, token: str) -> None:
        try:
            leases.give_back(self.org, self.id, token)
        except (psycopg.Error, PoolTimeout):
            log.warning("a lease could not be given back; it ends by itself")

    def _audit(self, action: str, detail: str) -> None:
        try:
            with db.connect() as conn:
                repo.add_audit(conn, self.org, self.id, action, detail, actor=self.ctx.email)
        except (psycopg.Error, PoolTimeout):
            log.warning("an audit entry of a refused or failed run could not be written")

    def _failed(self, why: str) -> None:
        self._audit("investigation_failed", f"Telemetry investigation failed: {why}. No diagnosis.")

    def _unavailable(self) -> RunError:
        return RunError(503, "storage_unavailable", "Storage is not available. Please try again.")

    def _unexpected(self, e: Exception) -> RunError:
        """The log gets the kind of error and the place, not its text: that could quote telemetry."""
        number = uuid.uuid4().hex[:8]
        log.error("telemetry investigation failed, error %s: %s\n%s", number, type(e).__name__, "".join(traceback.format_tb(e.__traceback__)))
        return RunError(500, "failed", f"The investigation failed (error {number}). Nothing was saved.", errorId=number)


def _steps(e: EvidenceSet) -> list[tuple[str, str]]:
    s = e.scope
    out = [("Time windows", f"incident {s.start:%Y-%m-%d %H:%M:%S} to {s.end:%H:%M:%S} UTC, lead-in from {s.lead:%H:%M:%S}, compared with {s.earlier:%H:%M:%S} to {s.lead:%H:%M:%S}" + ("; preliminary, because data may still arrive" if s.preliminary else "")),
           ("Telemetry read", f"{e.records} records of {len(e.services)} services")]
    now = [c for c in e.coverage if c.window == "incident"]
    if missing := [f"{c.service} {c.signal}" for c in now if c.status == "missing" and c.usual]:
        out.append(("Missing telemetry", f"usually sent, but not in the incident window: {', '.join(missing[:10])}" + (f" and {len(missing) - 10} more" if len(missing) > 10 else "")))
    if e.gaps:
        out.append(("Gaps", f"{len(e.gaps)} gap(s) in known metrics; nothing was filled in"))
    if e.expired:
        out.append(("No longer stored", f"part of these windows: {', '.join(e.expired)}"))
    if e.shortened:
        out.append(("Shortened", "; ".join(f"{x.what}: {x.used} of {x.available}" for x in e.shortened)))
    out.append(("Trace coverage", content.coverage_text(e)))
    return out


def _result(e: EvidenceSet, steps: list[dict], started: float) -> dict:
    """The same fields as every other investigation, so that the page and the reports keep working."""
    kinds = {k: sum(c.count for c in e.coverage if c.window == "incident" and c.signal == s) for k, s in retrieval.SIGNALS.items()}
    reason = NO_CAUSE_YET if e.records else NOTHING
    return {
        "mode": "telemetry", "note": reason, "hypotheses": [], "outcome": "insufficient", "outcomeReason": reason, "sop": [], "redactions": 0, "tokensApprox": 0, "retries": 0, "preliminary": e.scope.preliminary,
        "context": {"itemsIn": 0, "itemsSent": 0, "collapsed": 0, "dropped": 0, "outcome": "insufficient", "engine": content.ENGINE, "records": e.records},
        "dataQuality": {"total": sum(kinds.values()), "kinds": kinds, "missing": [k for k, n in kinds.items() if not n], "services": len(e.services)},
        "scope": content.scope(e), "evidence": content.summary(e), "steps": steps, "latencyMs": round((time.monotonic() - started) * 1000),
    }
