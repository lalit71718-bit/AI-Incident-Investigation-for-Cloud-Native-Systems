"""One investigation of stored telemetry, from the first check to the saved result.

It reads the telemetry, finds what is abnormal, looks for the cause with fixed rules and saves everything. A cause is a hypothesis: only a person can
confirm it. It never calls a model."""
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
from . import anomalies, content, dependencies, leases, related, retrieval, scope, scoring, snapshots, timeline
from .citations import Book
from .errors import RunError
from .evidence import EvidenceSet

log = logging.getLogger("aegis.investigation")

RUN_S, WAIT_S = 30, 10
_turn = threading.BoundedSemaphore(1)  # protects the memory of this one process, so it is not shared
_line = threading.BoundedSemaphore(4)  # those waiting for it; more are told at once that AEGIS is busy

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
            analysis, book = _judge(e, self.incident)
            for step in _findings(analysis):
                push(*step)
            self.control.check()
            book.steps(steps)
            wanted = book.close()
            result = _result(e, analysis, steps, started)
            saved = self._save(token, e, result, book, wanted)
            self._related()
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

    def _save(self, token: str, e: EvidenceSet, result: dict, book: Book, wanted: tuple) -> dict:
        """Investigation, snapshot, audit entry and the end of the lease: all or nothing."""
        self.control.check()
        with db.connect() as conn:
            conn.execute("SET LOCAL lock_timeout = '10s'")
            originals = book.originals(*retrieval.originals(conn, e.scope, *wanted))
            leases.hold(conn, self.org, self.id, token)
            iid = repo.save_investigation(conn, self.org, self.id, result)
            what = content.build(e, self.incident, iid, {k: result[k] for k in ("mode", "outcome", "outcomeReason", "hypotheses", "steps", "analysis")}, book, originals)
            shot = snapshots.save(conn, self.org, self.id, iid, content.ENGINE, e.scope.read_at, what)
            repo.add_audit(conn, self.org, self.id, "investigation_run", f"Telemetry investigation run ({content.ENGINE}); {e.records} records read; {result['analysis']['answer']}; evidence SHA-256 {shot['sha256']}", actor=self.ctx.email)
            conn.execute("DELETE FROM run_leases WHERE incident_id=%s AND org_id=%s AND token=%s", (self.id, self.org, token))
        self.saved = True
        # What is shown is exactly what was saved, so that no statement on the page names an item that is not in the snapshot.
        return {"investigationId": iid, "snapshot": shot | {"leftOut": what["leftOut"]}, "analysis": what["result"]["analysis"], "evidenceItems": what["evidence"]}

    # ---------- after ----------
    def _related(self) -> None:
        """Looks for related incidents when the run is already saved. It cannot change the run, and an error here does not lose it."""
        try:
            with db.connect() as conn:
                conn.execute("SET LOCAL statement_timeout = '5s'")
                related.update(conn, self.org, self.id)
        except Exception as e:
            log.error("related incidents were not updated: %s\n%s", type(e).__name__, "".join(traceback.format_tb(e.__traceback__)))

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


def _judge(e: EvidenceSet, incident: dict) -> tuple[dict, Book]:
    """Everything that is concluded, and the links to what it rests on. Plain calculations."""
    sig = anomalies.find(e)
    a = scoring.analyse(e, sig)
    a["impact"] = dependencies.summary(a["problems"], a["services"])
    a["timeline"] = timeline.build(e, sig, a, incident.get("createdAt"))
    timeline.warn(a)
    book = Book(e, sig, incident, a)
    book.scoring()
    book.timeline()
    return a, book


def _findings(a: dict) -> list[tuple[str, str]]:
    seen = [f"{o['service']} {o['signal']}" for o in a["observed"]]
    out = [("Abnormal signals", (", ".join(seen[:10]) + (f" and {len(seen) - 10} more" if len(seen) > 10 else "")) or "none"),
           ("Dependencies", f"{len(a['dependencies'])} connection(s) proven by traces")]
    if a["problems"]:
        out.append(("Problems", f"{len(a['problems'])}, compared over all stored traces: " + ", ".join(f"{p['requests']} failed or slow requests" if p["connectedByTraces"] else "one without traces" for p in a["problems"][:5])))
    t = a["timeline"]
    out.append(("Timeline", f"{len(t['events'])} events; recovery: {t['recovery']['status']}" + (f" at {t['recovery']['at'][11:19]} UTC" if t["recovery"]["at"] else "")))
    if t["notKnown"]:
        out.append(("Cannot be known", "; ".join(f"{x['service']} sent no {x['signal']} after {x['lastRecord'][11:19]} UTC" for x in t["notKnown"][:5])))
    return [*out, ("Answer", a["answer"])]


OUTCOMES = {scoring.SUSPECTED: "diagnosis", scoring.INSUFFICIENT: "insufficient", scoring.NO_FAULT: "no-fault"}


def _hypotheses(a: dict) -> tuple[list[dict], list[dict]]:
    """Only named causes, in the form that the page knows. The cited items are the observations and the shares behind the points."""
    items, hyps = [], []
    for p in a["problems"]:
        for c in p["causes"]:
            points = next(x for x in p["candidates"] if x["service"] == c["service"])
            mine = []
            for o in (o for o in a["observed"] if o["service"] == c["service"]):
                mine.append({"id": f"E{len(items) + len(mine) + 1}", "kind": {"logs": "log", "metrics": "metric", "traces": "span"}[o["data"]], "service": c["service"], "ts": o["began"] or "", "text": o["text"], "snapshotItems": o["evidence"]})
            for x in (x for x in points["supports"] if x["traces"]):
                mine.append({"id": f"E{len(items) + len(mine) + 1}", "kind": "span", "service": c["service"], "ts": "", "text": f"{x['text']} (for example trace {x['traces'][0]})", "snapshotItems": x["evidence"]})
            items += mine
            against = "; ".join(x["text"] for x in points["opposes"]) or "nothing in the stored data"
            others = [x["service"] for x in p["causes"] if x is not c]
            text = f"For it: {'; '.join(x['text'] for x in points['supports'])}. Against it: {against}. Confidence is {c['confidence']}: {'; '.join(c['confidenceReasons'])}."
            hyps.append({"title": c["title"], "service": c["service"], "confidence": c["confidence"], "rationale": text + (f" {', '.join(others)} fits about as well." if others else "") + (f" {c['open']}" if c["open"] else ""),
                         "evidence": [{"id": i["id"], "service": i["service"], "verified": True, "item": i} for i in mine], "status": "confirmed-by-verifier", "problem": p["problem"], "failure": c["failure"]})
    return hyps, items


def _result(e: EvidenceSet, a: dict, steps: list[dict], started: float) -> dict:
    """The same fields as every other investigation, so that the page and the reports keep working."""
    kinds = {k: sum(c.count for c in e.coverage if c.window == "incident" and c.signal == s) for k, s in retrieval.SIGNALS.items()}
    reason, outcome = (a["reason"], OUTCOMES[a["answer"]]) if e.records else (NOTHING, "insufficient")
    hyps, items = _hypotheses(a)
    return {
        "mode": "telemetry", "note": "Calculated with fixed rules from the stored telemetry. No model was used.", "hypotheses": hyps, "outcome": outcome, "outcomeReason": reason, "sop": [], "redactions": 0, "tokensApprox": 0, "retries": 0, "preliminary": e.scope.preliminary,
        "context": {"itemsIn": 0, "itemsSent": 0, "collapsed": 0, "dropped": 0, "outcome": outcome, "engine": content.ENGINE, "records": e.records, "observed": [{"service": o["service"], "signal": o["signal"], "text": o["text"]} for o in a["observed"][:50]]},
        "dataQuality": {"total": sum(kinds.values()), "kinds": kinds, "missing": [k for k, n in kinds.items() if not n], "services": len(e.services)},
        "telemetry": items, "analysis": a, "scope": content.scope(e), "evidence": content.summary(e), "steps": steps, "latencyMs": round((time.monotonic() - started) * 1000),
    }
