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
