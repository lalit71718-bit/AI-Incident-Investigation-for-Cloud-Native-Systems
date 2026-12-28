"""What one run read, in one common form. Every later part receives this object and cannot change it."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .scope import Scope


@dataclass(frozen=True, slots=True)
class Ref:
    """The records behind a value: how many, a few of them, and a checksum over the ids of all."""
    count: int
    ids: tuple[int, ...]
    sha256: str


@dataclass(frozen=True, slots=True)
class Requests:
    """Requests that a service answered in one minute. `source` says who counted: counter, histogram or span."""
    service: str
    window: str
    minute: datetime
    source: str
    total: float
    server_errors: float
    client_errors: float
    p50_ms: float | None
    p95_ms: float | None
    ref: Ref


@dataclass(frozen=True, slots=True)
class Reading:
    """A known metric in its base unit: cpu in cores, memory as a share of the limit, health 0 or 1, connections as a number."""
    service: str
    measure: str
    name: str
    labels: tuple[tuple[str, str], ...]
    window: str
    at: datetime
    value: float
    ids: tuple[int, ...]
    own_time: bool  # False: the record had no usable time of its own, so it says nothing about who was first


@dataclass(frozen=True, slots=True)
class Span:
    id: int
    span_id: str
    parent_id: str | None
    service: str
    name: str
    kind: str
    failed: bool
    at: datetime
    ms: float | None
    own_ms: float | None
    code: str | None
    calls: str | None  # for a client span: the service or database that it names
    parent_missing: bool
    own_time: bool


@dataclass(frozen=True, slots=True)
class Trace:
    """Opened for display and as an example. No number is calculated from opened traces."""
    trace_id: str
    group: str  # failed, slow or normal
    at: datetime
    ms: float
    span_count: int
    spans: tuple[Span, ...]


@dataclass(frozen=True, slots=True)
class TraceCount:
    """All stored traces of a window, counted by the database."""
    window: str
    total: int
    failed: int
    incomplete: int


@dataclass(frozen=True, slots=True)
class LogPattern:
    service: str
    window: str
    pattern: str
    count: int
    first: datetime
    last: datetime
    example: str
    ref: Ref
    critical: int             # lines of the highest level: a crash or a request that could not be finished
    began: datetime | None    # first line with a usable time of its own


@dataclass(frozen=True, slots=True)
class LogLine:
    id: int
    service: str
    at: datetime
    level: str
    text: str
    trace_id: str | None
    own_time: bool


@dataclass(frozen=True, slots=True)
class Coverage:
    """One kind of signal of one service in one window. status: present, missing, gap, shortened or no longer stored."""
    service: str
    signal: str
    window: str
    status: str
    count: int
    first: datetime | None
    last: datetime | None
    arrival_time: int  # records whose own time was unusable
    usual: bool        # the service sends this kind of signal at other times


@dataclass(frozen=True, slots=True)
class Gap:
    service: str
    metric: str
    start: datetime
    end: datetime
    missing: int
    every_s: float


@dataclass(frozen=True, slots=True)
class Shortened:
    what: str
    used: int
    available: int


@dataclass(frozen=True, slots=True)
class RequestCoverage:
    """How many of the requests counted by the services are stored as traces. share None: not known, because nobody counts."""
    stored: int
    counted: int | None
    share: float | None


@dataclass(frozen=True)
class EvidenceSet:
    scope: Scope
    records: int                     # all records in the three windows
    recent: int                      # of them, received in the last minutes before the reading; used to count late ones exactly
    services: tuple[str, ...]
    requests: tuple[Requests, ...]
    readings: tuple[Reading, ...]
    unknown_metrics: tuple[str, ...]  # listed, not judged
    trace_counts: tuple[TraceCount, ...]
    traces: tuple[Trace, ...]
    log_patterns: tuple[LogPattern, ...]
    log_lines: tuple[LogLine, ...]
    coverage: tuple[Coverage, ...]
    gaps: tuple[Gap, ...]
    expired: tuple[str, ...]         # windows that are partly or fully no longer stored
    request_coverage: RequestCoverage
    shortened: tuple[Shortened, ...]
    rows: int                        # sent by the database for this run
    latency: tuple["Latency", ...]
    facts: "TraceFacts"
    releases: tuple["Release", ...] = ()  # shown and used for the choice of an action. The scoring never reads them


@dataclass(frozen=True, slots=True)
class Release:
    """The pipeline of the company said: a new version of this service is live. AEGIS did not measure this."""
    record: int
    service: str
    window: str
    at: datetime
    version: str
    previous: str
    commit: str | None
    previous_commit: str | None
    title: str
    files: str
    diff: str
    takes_back: bool  # it only undoes an earlier release


# ---------- calculated by the database over all stored traces, never over the opened ones ----------

@dataclass(frozen=True, slots=True)
class Steps:
    """Requests that a service answered (seen_by own), or calls to something that sent no step of its own for them (seen_by callers)."""
    owner: str
    window: str
    seen_by: str
    total: int
    failed: int
    slow: int
    unreachable: int
    p95_ms: float | None
    ids: tuple[int, ...]  # a few failed or slow ones
    sha256: str           # over the ids of all


@dataclass(frozen=True, slots=True)
class Share:
    """What one owner has in the requests of one pattern."""
    owner: str
    bad_steps: int
    explained: int
    extra_ms: float
    unknown_ms: float  # own time without a normal value to compare with


@dataclass(frozen=True, slots=True)
class TracePattern:
    """Failed or slow requests that look alike: the same services, the same origins."""
    requests: int
    failed: bool
    slow: bool
    origins: tuple[str, ...]  # owners of failed steps without a failed step below
    slow_by: tuple[str, ...]  # owners of at least a quarter of the extra time
    owners: tuple[str, ...]
    shares: tuple[Share, ...]
    examples: tuple[str, ...]  # trace ids
    first: datetime            # when the first and the last of these requests began
    last: datetime
    sha256: str                # over all trace ids


@dataclass(frozen=True, slots=True)
class Chain:
    """A bad step of the first owner inside bad steps of the last one, in this many requests."""
    path: tuple[str, ...]
    requests: int
    examples: tuple[str, ...]
    sha256: str


@dataclass(frozen=True, slots=True)
class Call:
    caller: str
    target: str
    window: str
    observed: bool  # False: the target sent nothing for these calls
    calls: int
    failed: int
    requests: int
    examples: tuple[str, ...]
    sha256: str


@dataclass(frozen=True, slots=True)
class Began:
    owner: str
    what: str  # failed or slow
    at: datetime
    id: int    # the record that shows it


@dataclass(frozen=True, slots=True)
class Ended:
    """A possible end of failed or slow requests, and what followed it until the end of the window."""
    owner: str
    what: str
    at: datetime             # the last bad request
    id: int
    after: int               # requests after it
    good: int                # of them, not failed (or not slow)
    next: datetime | None    # the first good one
    next_id: int | None
    seen: datetime | None    # the last good one


@dataclass(frozen=True, slots=True)
class TraceFacts:
    steps: tuple[Steps, ...]
    patterns: tuple[TracePattern, ...]
    chains: tuple[Chain, ...]
    calls: tuple[Call, ...]
    began: tuple[Began, ...]
    ended: tuple[Ended, ...]


@dataclass(frozen=True, slots=True)
class Latency:
    """p95 of a whole window, from the histograms that a service sends."""
    service: str
    window: str
    total: float
    p95_ms: float | None
