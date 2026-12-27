"""Recovery check. The shared table also runs against lib/recovery.ts (harness/workbench-test.mjs), so both versions must agree."""
import json
from pathlib import Path

import pytest

from app import core

CASES = json.loads((Path(__file__).parent / "recovery_cases.json").read_text(encoding="utf-8"))["cases"]


def window(w: dict | None) -> list[dict]:
    if w is None:
        return []
    items = [{"id": f"l{n}", "kind": "log", "service": "pay", "ts": "10:00:00", "text": "ERROR charge failed"} for n in range(w["errors"])]
    if w["ms"] is not None:
        note = f" (normal: {w['normal']})" if "normal" in w else ""
        items.append({"id": "m1", "kind": "metric", "service": "pay", "ts": "10:00:00", "text": "p95_latency_ms" + note, "value": w["ms"]})
    # another service in the same window must never count
    return [*items, {"id": "x", "kind": "log", "service": "other", "ts": "10:00:00", "text": "ERROR unrelated"}]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_shared_cases(case):
    report = core.compare_recovery(window(case["before"]), window(case["after"]), "pay")
    assert report["verdict"] == case["verdict"], report


def test_the_reason_says_why_it_counts_as_recovered():
    r = core.compare_recovery(window({"errors": 2, "ms": 40}), window({"errors": 0, "ms": 45}), "pay")
    assert r["reason"] == "No error logs any more, and latency was not a problem before the change and did not get worse."
    assert (r["before"], r["after"]) == ({"errorLogs": 2, "maxLatencyMs": 40}, {"errorLogs": 0, "maxLatencyMs": 45})


def test_the_normal_latency_beside_the_value_counts_too():
    before = window({"errors": 2, "ms": 900})
    before[2]["baseline"] = 40
    assert core.compare_recovery(before, window({"errors": 0, "ms": 880}), "pay")["verdict"] == "not-recovered"
