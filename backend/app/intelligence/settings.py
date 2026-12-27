"""All numbers of the scoring, in one place and with a version. Section 4 of docs/STAGE_2_2_DESIGN.md.

They are starting values, not measured ones. They may change only while the ten known scenarios are developed and are frozen before the
unseen variants are opened. Every snapshot holds a copy and its checksum."""
import hashlib
import json

VERSION = "2.2-scoring-1"

SCORING = {
    # Step 1: is a signal abnormal? Always a minimum amount and a minimum change.
    "requests": 10, "failures": 3, "error_points": 0.02, "error_times": 2,
    "slow_times": 1.5, "slow_ms": 100, "very_slow_times": 5, "very_slow_ms": 50,
    "cpu_readings": 3, "cpu_times": 2, "cpu_cores": 0.25,
    "memory_full": 0.95, "memory_high": 0.85, "memory_points": 0.10,
    "health_readings": 2, "database_calls": 3, "connections_used": 0.90,
    "log_lines": 3, "log_times": 2,
    # Step 2: points
    "origin": 35, "not_reachable": 25, "exhausted": 20, "crash": 15, "kind": 5, "kinds": 15, "first": 10, "same_time": 5, "coverage": 15,
    "explained": 30, "no_sign": 15, "later": 10,
    "same_time_s": 10,       # or one reading interval, when that is longer
    # Steps 3 to 5: when is a cause named, and how sure
    "minimum": 35, "tie": 10, "close": 20, "high": 70, "medium": 50,
    "origin_minimum": 0.10,  # a service in which almost no failed or slow request starts is not connected to them by the traces
    "incomplete_some": 0.20, "incomplete_many": 0.50, "stored_minimum": 0.80,
    "impact_traces": 3,
    "group_requests": 3, "group_overlap": 0.10, "group_explained": 0.50,  # when do two origins belong to one problem? See scoring.problems
}
SCORING_SHA = hashlib.sha256(json.dumps(SCORING, sort_keys=True).encode()).hexdigest()


def slower(now: float | None, before: float | None) -> bool:
    """The rule for response times, also used for single steps."""
    s = SCORING
    return now is not None and before is not None and (now >= before * s["slow_times"] and now >= before + s["slow_ms"] or now >= before * s["very_slow_times"] and now >= before + s["very_slow_ms"])


def slower_sql(now: str, before: str) -> str:
    """The same rule for the database. A test compares both."""
    s = SCORING
    return f"(({now}) >= ({before}) * {s['slow_times']} AND ({now}) >= ({before}) + {s['slow_ms']} OR ({now}) >= ({before}) * {s['very_slow_times']} AND ({now}) >= ({before}) + {s['very_slow_ms']})"
