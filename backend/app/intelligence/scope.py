"""Which telemetry belongs to an incident: one environment, one kind of data, and three windows in UTC. Plain calculations."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .errors import RunError

CLASSES = ("live", "synthetic", "historical")
SHORTEST, LONGEST = timedelta(minutes=1), timedelta(hours=6)
LEAD, EARLIER_MIN = timedelta(minutes=10), timedelta(minutes=15)
SETTLED = timedelta(minutes=2)  # telemetry may arrive this late
ENVIRONMENT = re.compile(r"[a-z0-9][a-z0-9._-]{0,39}")
FIELDS = {"start", "end", "environment", "source"}


def _invalid(message: str) -> RunError:
    return RunError(400, "invalid_scope", message)


def _utc(value, what: str) -> datetime:
    """A time without a zone would be a guess, so it is refused."""
    try:
        t = datetime.fromisoformat(value) if isinstance(value, str) and len(value) <= 40 else None
        if t is not None and t.tzinfo is not None:
            return t.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        pass
    raise _invalid(f"The {what} must be a date and time with its time zone, for example 2026-01-31T10:00:00Z.")


def parse(raw, now: datetime) -> dict:
    """The telemetry scope of a new incident, as sent by the page. The company is not part of it: it comes from the session only."""
    if not isinstance(raw, dict) or set(raw) - FIELDS:
        raise _invalid("The telemetry scope has only these fields: start, end, environment, source.")
    env, cls = raw.get("environment"), raw.get("source")
    if not isinstance(env, str) or not ENVIRONMENT.fullmatch(env):
        raise _invalid("Choose exactly one environment.")
    if not isinstance(cls, str) or cls not in CLASSES:
        raise _invalid("Choose exactly one kind of data: live, synthetic or historical.")
    start = _utc(raw.get("start"), "start")
    end = None if raw.get("end") in (None, "") else _utc(raw["end"], "end")
    if start.year < 2000:
        raise _invalid("The start must be after the year 2000.")
    if start >= now:
        raise _invalid("The start is in the future.")
    if end is not None:
        if end > now:
            raise _invalid("The end is in the future. Leave it empty while the incident is still going on.")
        _length(end - start)
    return {"startedAt": start, "endedAt": end, "environment": env, "source": cls}


def _length(d: timedelta) -> None:
    if d < SHORTEST:
        raise _invalid("The incident must last at least 1 minute.")
    if d > LONGEST:
        raise _invalid("The incident window can be at most 6 hours. Choose the part in which the problem began.")


@dataclass(frozen=True)
class Scope:
    org_id: str
    environment: str
    data_class: str
    read_at: datetime
    earlier: datetime   # start of the earlier window, which gives the normal values
    lead: datetime      # start of the lead-in = end of the earlier window
    start: datetime     # start of the incident window = end of the lead-in
    end: datetime       # the end of the incident, or the reading time
    open: bool          # the incident had no end when it was read

    @property
    def preliminary(self) -> bool:
        return self.open or self.read_at - self.end < SETTLED

    def windows(self) -> tuple[tuple[str, datetime, datetime], ...]:
        return ("earlier", self.earlier, self.lead), ("lead", self.lead, self.start), ("incident", self.start, self.end)


def build(org_id: str, incident_scope: dict, read_at: datetime) -> Scope:
    start, end = incident_scope["startedAt"], incident_scope["endedAt"]
    stop = min(end, read_at) if end else read_at
    if not end and stop - start > LONGEST:
        raise _invalid("This incident has no end and began more than 6 hours ago. Report it again with a start and an end.")
    _length(stop - start)
    lead = start - LEAD
    return Scope(org_id, incident_scope["environment"], incident_scope["source"], read_at, lead - max(stop - start, EARLIER_MIN), lead, start, stop, end is None)
