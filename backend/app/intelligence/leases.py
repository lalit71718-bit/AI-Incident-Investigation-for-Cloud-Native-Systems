"""Limits on telemetry runs that hold for all servers together. They live in the shared database, and only its clock counts.

One transaction takes both: the lease of the incident and one of the company's hourly runs. Each is a single statement that checks and
writes together, so two servers can never both pass. If the database cannot be asked, no run starts: there is no local fallback."""
from __future__ import annotations

import uuid
from datetime import timedelta

from .. import db
from .errors import RunError

LEASE_S = 60          # a server that dies cannot give its lease back: it ends by itself
RUNS, WINDOW_MIN = 30, 60


def _busy() -> RunError:
    return RunError(409, "already_running", "This incident is already being investigated.")


def refuse_if_running(org_id: str, incident_id: str) -> None:
    """A quick look before waiting for this server's turn. take() decides."""
    with db.read() as conn:
        if conn.execute("SELECT 1 FROM run_leases WHERE incident_id=%s AND org_id=%s AND expires_at > clock_timestamp()", (incident_id, org_id)).fetchone():
            raise _busy()


def take(org_id: str, incident_id: str) -> str:
    """Returns the token of the new run, or raises and leaves nothing behind. now() would be the start of the transaction, before any waiting."""
    token = str(uuid.uuid4())
    with db.connect() as conn:
        conn.execute("SET LOCAL lock_timeout = '10s'")
        got = conn.execute(
            """INSERT INTO run_leases AS l (incident_id, org_id, token, acquired_at, expires_at)
               VALUES (%(i)s, %(o)s, %(t)s, clock_timestamp(), clock_timestamp() + make_interval(secs => %(s)s))
               ON CONFLICT (incident_id) DO UPDATE SET token=%(t)s, acquired_at=clock_timestamp(), expires_at=clock_timestamp() + make_interval(secs => %(s)s)
               WHERE l.org_id=%(o)s AND l.expires_at <= clock_timestamp()
               RETURNING 1""", {"i": incident_id, "o": org_id, "t": token, "s": LEASE_S}).fetchone()
        if not got:
            raise _busy()
        got = conn.execute(
            """INSERT INTO run_quota AS q (org_id, starts) VALUES (%(o)s, ARRAY[clock_timestamp()])
               ON CONFLICT (org_id) DO UPDATE SET starts=ARRAY(SELECT s FROM unnest(q.starts) s WHERE s > clock_timestamp() - make_interval(mins => %(m)s) ORDER BY s) || clock_timestamp()
               WHERE (SELECT count(*) FROM unnest(q.starts) s WHERE s > clock_timestamp() - make_interval(mins => %(m)s)) < %(n)s
               RETURNING 1""", {"o": org_id, "m": WINDOW_MIN, "n": RUNS}).fetchone()
        if not got:
            r = conn.execute("SELECT s, clock_timestamp() AS now FROM run_quota, unnest(starts) s WHERE org_id=%s ORDER BY s DESC OFFSET %s LIMIT 1", (org_id, RUNS - 1)).fetchone()
            free = r["s"] + timedelta(minutes=WINDOW_MIN)
            wait = max(1, int((free - r["now"]).total_seconds()) + 1)
            raise RunError(429, "hourly_limit", f"Your company has used its {RUNS} telemetry investigations of the last {WINDOW_MIN} minutes. The next one is possible in {-(-wait // 60)} min.",
                           nextAt=free.isoformat(), retryAfter=wait)
    return token


def give_back(org_id: str, incident_id: str, token: str) -> None:
    """Only the holder can do this: another token changes nothing."""
    with db.connect() as conn:
        conn.execute("DELETE FROM run_leases WHERE incident_id=%s AND org_id=%s AND token=%s", (incident_id, org_id, token))


def hold(conn, org_id: str, incident_id: str, token: str) -> None:
    """Inside the saving transaction: the lease must still be ours, and nobody can take it over until the transaction ends."""
    if not conn.execute("SELECT 1 FROM run_leases WHERE incident_id=%s AND org_id=%s AND token=%s AND expires_at > clock_timestamp() FOR UPDATE", (incident_id, org_id, token)).fetchone():
        raise RunError(409, "lease_lost", "This run took too long and was replaced. Nothing was saved. Please start it again.")
