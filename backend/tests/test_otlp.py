"""OTLP -> common form: pure functions, no database."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from app import otlp
from app.telemetry_store import points, quantile, tree

NOW = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
ORG = "11111111-1111-1111-1111-111111111111"
CONN = {"id": "c", "org_id": ORG, "environment": "staging", "data_class": "synthetic"}
T, S = "a" * 32, "b" * 16


def ns(seconds=0):
    return str(int((NOW + timedelta(seconds=seconds)).timestamp() * 1_000_000_000))


def attr(**k):
    return [{"key": a.replace("__", "."), "value": {"stringValue": v}} for a, v in k.items()]


def request(signal, recs, **resource):
    outer, middle, inner = otlp._SHAPE[signal]
    return {outer: [{"resource": {"attributes": attr(**({"service__name": "Orders"} | resource))}, middle: [{inner: recs}]}]}


def run(signal, recs, **resource):
    return otlp.normalize_all(signal, request(signal, recs if isinstance(recs, list) else [recs], **resource), CONN, NOW)


def one(signal, rec, **resource):
    rows, refused = run(signal, rec, **resource)
    assert not refused, refused
    return rows[0]


def why(signal, rec, **resource):
    rows, refused = run(signal, rec, **resource)
    assert not rows
    return refused[0][0]


def log(**k):
    return {"timeUnixNano": ns(-5), "severityNumber": 9, "body": {"stringValue": "hello"}} | k


def span(**k):
    return {"traceId": T, "spanId": S, "name": "GET /", "startTimeUnixNano": ns(-2), "endTimeUnixNano": ns(-1)} | k


def gauge(value=1.5, **p):
    return {"name": "cpu", "unit": "1", "gauge": {"dataPoints": [{"timeUnixNano": ns(-5), "asDouble": value} | p]}}


# ---------- logs ----------

def test_a_complete_log_keeps_every_field():
    r = one("logs", log(traceId=T.upper(), spanId=S, attributes=attr(order="7")))
    assert (r["service"], r["severity"], r["body"], r["trace_id"], r["span_id"]) == ("orders", "INFO", "hello", T, S)
    assert r["ts"] == NOW - timedelta(seconds=5) and r["attributes"] == {"order": "7"} and r["issues"] == []


@pytest.mark.parametrize("number,text,level", [(5, None, "DEBUG"), (9, None, "INFO"), (13, None, "WARNING"), (17, None, "ERROR"), (21, None, "CRITICAL"), ("SEVERITY_NUMBER_WARN2", None, "WARNING"),
                                               (None, "warn", "WARNING"), (None, "Fatal", "CRITICAL"), (0, "error", "ERROR"), (None, None, "UNSET"), (99, "loud", "UNSET"), ([1], {}, "UNSET")])
def test_levels(number, text, level):
    assert one("logs", log(severityNumber=number, severityText=text))["severity"] == level


@pytest.mark.parametrize("rec,ts,issue", [
    ({"timeUnixNano": "0", "observedTimeUnixNano": ns(-9)}, NOW - timedelta(seconds=9), "timestamp_from_observed"),
    ({"timeUnixNano": None}, NOW, "timestamp_missing"),
    ({"timeUnixNano": "yesterday"}, NOW, "timestamp_invalid"),
    ({"timeUnixNano": True}, NOW, "timestamp_invalid"),
    ({"timeUnixNano": "-5"}, NOW, "timestamp_invalid"),
    ({"timeUnixNano": "1700000000"}, NOW, "timestamp_invalid"),  # seconds sent as nanoseconds: the year 1970
    ({"timeUnixNano": "9" * 40}, NOW, "timestamp_invalid"),
    ({"timeUnixNano": ns(3600)}, NOW, "timestamp_future"),
])
def test_unusable_times_are_filled_and_reported(rec, ts, issue):
    r = one("logs", log(**rec))
    assert r["ts"] == ts and issue in r["issues"]
    assert r["raw"]["record"].get("timeUnixNano") == rec["timeUnixNano"]  # what was received stays visible


def test_exception_information_is_kept():
    a = attr(exception__type="KeyError", exception__message="'sku'", exception__stacktrace="Traceback ...")
    assert one("logs", log(attributes=a))["attributes"]["exception.stacktrace"] == "Traceback ..."
    r = one("logs", log(body=None, attributes=a))
    assert r["body"] == "'sku'" and "body_missing" in r["issues"]


def test_structured_and_long_bodies():
    r = one("logs", log(body={"kvlistValue": {"values": [{"key": "n", "value": {"intValue": "3"}}, {"key": "l", "value": {"arrayValue": {"values": [{"boolValue": True}]}}}]}}))
    assert json.loads(r["body"]) == {"n": 3, "l": [True]}
    r = one("logs", log(body={"stringValue": "x" * 9000}))
    assert len(r["body"]) == otlp.MAX_BODY and "body_shortened" in r["issues"] and len(r["raw"]["record"]["body"]["stringValue"]) == 9000


def test_bad_logs():
    assert why("logs", log(body=None)) == "log_without_text"
    assert why("logs", log(body={"stringValue": "x" * 70_000})) == "record_too_large"
    assert why("logs", "text") == "malformed_record"
    r = one("logs", log(traceId="xyz", spanId="0" * 16, attributes="nonsense"))
    assert r["trace_id"] is None and {"trace_id_invalid", "span_id_invalid", "attributes_malformed"} <= set(r["issues"])
    deep = {"stringValue": "x"}
    for _ in range(60):
        deep = {"arrayValue": {"values": [deep]}}
    assert why("logs", log(body=deep)) == "too_deep"


def test_one_bad_record_does_not_stop_the_others():
    rows, refused = run("logs", [log(), 5, log(body=None), log(body={"stringValue": "second"})])
    assert [r["body"] for r in rows] == ["hello", "second"] and [r for r, _ in refused] == ["malformed_record", "log_without_text"]


def test_characters_the_database_cannot_hold():
    r = one("logs", log(body={"stringValue": "a\x00b\ud800c"}))
    assert r["body"] == "a\ufffdb\ufffdc" and "characters_replaced" in r["issues"]
    json.dumps(r["raw"]).encode("utf8")


# ---------- owner ----------

def test_the_data_cannot_choose_its_owner():
    assert why("logs", log(), aegis__org_id="22222222-2222-2222-2222-222222222222") == "organization_mismatch"
    assert one("logs", log(), aegis__org_id=ORG)
    assert why("logs", log(), deployment__environment__name="production") == "environment_mismatch"
    assert why("logs", log(), deployment__environment="production") == "environment_mismatch"
    assert one("logs", log(), deployment__environment__name="Staging")


def test_a_missing_service_is_visible():
    for name in ("", "unknown_service:python"):
        assert "service_missing" in one("logs", log(), service__name=name)["issues"]


# ---------- spans ----------

def test_a_span():
    r = one("traces", span(parentSpanId="c" * 16, kind=3, status={"code": 2, "message": "boom"}, events=[{"name": "exception", "attributes": attr(exception__type="Timeout")}]))
    assert (r["status"], r["duration_ms"], r["parent_span_id"]) == ("error", 1000, "c" * 16)
    assert r["attributes"] == {"exception.type": "Timeout", "status.message": "boom", "span.kind": "client"}


def test_bad_spans():
    for k in ({"traceId": ""}, {"traceId": "0" * 32}, {"spanId": "zz"}, {"spanId": 7}):
        assert why("traces", span(**k)) == "span_without_valid_ids"
    r = one("traces", span(endTimeUnixNano=ns(-60)))
    assert r["duration_ms"] is None and "duration_unknown" in r["issues"]
    assert "parent_span_id_invalid" in one("traces", span(parentSpanId="zz"))["issues"]
    r = one("traces", span(parentSpanId="0" * 16))
    assert r["parent_span_id"] is None and r["issues"] == []


def test_the_call_tree():
    def s(n, i, p=None):
        return {"id": n, "spanId": i, "parentSpanId": p}
    out = tree([s(1, "a"), s(2, "c", "b"), s(3, "b", "a"), s(4, "x", "gone"), s(5, "p", "q"), s(6, "q", "p")])
    assert [(x["spanId"], x["depth"], x["parentMissing"]) for x in out] == [("a", 0, False), ("b", 1, False), ("c", 2, False), ("x", 0, True), ("p", 0, False), ("q", 1, False)]


# ---------- metrics ----------

def test_metric_types():
    r = one("metrics", gauge(attributes=attr(core="0")))
    assert (r["name"], r["value"], r["type"], r["unit"], r["attributes"]) == ("cpu", 1.5, "gauge", "1", {"core": "0"})
    p = {"timeUnixNano": ns(), "asInt": "7"}
    for monotonic, temporality, type_ in ((True, 2, "counter"), (False, 2, "gauge"), (True, 1, "delta")):
        assert one("metrics", {"name": "n", "sum": {"isMonotonic": monotonic, "aggregationTemporality": temporality, "dataPoints": [p]}})["type"] == type_
    h = one("metrics", {"name": "h", "histogram": {"aggregationTemporality": 2, "dataPoints": [{"timeUnixNano": ns(), "count": "3", "sum": 6, "explicitBounds": [1, 5], "bucketCounts": ["1", "1", "1"]}]}})
    assert h["type"] == "histogram" and h["detail"] == {"count": 3, "sum": 6, "bounds": [1, 5], "buckets": [1, 1, 1]}


@pytest.mark.parametrize("metric,reason", [
    (gauge(float("nan")), "value_not_finite"), (gauge("Infinity"), "value_not_finite"), (gauge(None), "value_missing"), (gauge(True), "value_missing"), (gauge("high"), "value_invalid"),
    (gauge(flags=1), "no_recorded_value"), (gauge() | {"name": "bad name"}, "metric_name_invalid"), (gauge() | {"name": None}, "metric_name_invalid"), ({"name": "x"}, "malformed_record"),
    (gauge(attributes=attr(**{f"l{i}": "x" for i in range(21)})), "too_many_labels"), (gauge(attributes=attr(url="x" * 301)), "label_too_long"),
    ({"name": "h", "histogram": {"dataPoints": [{"count": 1, "sum": 1, "explicitBounds": [1], "bucketCounts": [1]}]}}, "histogram_invalid"),
    ({"name": "h", "exponentialHistogram": {"dataPoints": [{"count": 1}]}}, "metric_type_not_supported"),
])
def test_bad_metrics(metric, reason):
    assert why("metrics", metric) in (reason, "value_invalid" if reason == "value_missing" else reason)


def row(sec, value, detail=None):
    return {"ts": NOW + timedelta(seconds=sec), "value": value, "detail": detail}


def test_counters_become_rates_even_out_of_order_and_after_a_restart():
    out = points("counter", [row(20, 30), row(0, 10), row(10, 20), row(30, 5)])
    assert [p["value"] for p in out] == [1, 1, 0.5]


def test_histograms_become_average_and_p95():
    a, b = {"count": 0, "sum": 0, "bounds": [1, 2], "buckets": [0, 0, 0]}, {"count": 10, "sum": 15, "bounds": [1, 2], "buckets": [5, 5, 0]}
    p, = points("histogram", [row(0, 0, a), row(10, 15, b)])
    assert p["value"] == 1.5 and p["perSecond"] == 1 and p["p95"] == pytest.approx(1.9)
    assert points("histogram", [row(0, 0, a), row(10, 0, a)])[0]["value"] is None
    assert quantile(0.95, [1], [0, 4]) == 1 and quantile(0.5, [], []) is None


# ---------- duplicates, secrets, transport ----------

def test_fingerprints():
    a, b = one("logs", log()), one("logs", log())
    assert a["fingerprint"] == b["fingerprint"] != one("logs", log(body={"stringValue": "other"}))["fingerprint"]
    rows, _ = run("logs", [log(timeUnixNano=None)] * 2)  # without a time it is not known whether this is a repeat: keep both
    assert rows[0]["fingerprint"] != rows[1]["fingerprint"]


def test_secrets_are_hidden_in_the_derived_fields_and_examples():
    r = one("logs", log(body={"stringValue": "login password=hunter2222 for ana@example.com"}, attributes=attr(db__password="hunter2222", note="Bearer abc.def")))
    assert "hunter2222" not in json.dumps([r["body"], r["attributes"]]) and "ana@" not in r["body"] and "abc.def" not in r["attributes"]["note"]
    assert "hunter2222" not in json.dumps(r["raw"]) and "ana@" not in json.dumps(r["raw"]) and "secrets_hidden" in r["issues"]  # nor in the original that is stored
    _, refused = run("traces", span(spanId="", attributes=attr(api_key="hunter2222")))
    assert "hunter2222" not in refused[0][1]


def test_protobuf_and_json_give_the_same_record():
    from google.protobuf.json_format import ParseDict
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
    import base64
    d = request("traces", [span(kind=2, status={"code": 1})])
    pb = json.loads(json.dumps(d))
    s = pb["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    s["traceId"], s["spanId"] = (base64.b64encode(bytes.fromhex(x)).decode() for x in (T, S))
    wire = ParseDict(pb, ExportTraceServiceRequest()).SerializeToString()
    assert otlp.decode("traces", wire, False) == otlp.decode("traces", json.dumps(d).encode(), True)


def test_unreadable_requests():
    for body, as_json in ((b"{", True), (b"[]", True), (b"\xff\xff\xff", False), (b"[" * 200_000, True)):
        with pytest.raises(otlp.Malformed):
            otlp.decode("logs", body, as_json)
    with pytest.raises(otlp.Malformed):
        list(otlp.records("logs", {"resourceSpans": []}))
    assert list(otlp.records("logs", {})) == []
    assert otlp.normalize_all("logs", {"resourceLogs": {"a": 1}}, CONN, NOW)[1][0][0] == "malformed_record"
