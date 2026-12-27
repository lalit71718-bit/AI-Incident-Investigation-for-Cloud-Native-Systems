"""OTLP (OpenTelemetry) logs, metrics and traces -> the common form of telemetry_records.

Pure functions, no I/O. Protobuf and JSON requests become the same OTLP JSON structure first, so there is one set of rules. A bad record is
refused with a reason and never stops the good ones. A record that can be used after filling a gap is kept, and the gap is listed in `issues`.
What was received is kept next to the derived fields, with secrets replaced before it is stored."""
from __future__ import annotations

import base64
import hashlib
import json
import math
import re
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any

from google.protobuf.descriptor import FieldDescriptor as FD
from google.protobuf.json_format import MessageToDict
from google.protobuf.message import DecodeError
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest, ExportLogsServiceResponse
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest, ExportMetricsServiceResponse
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest, ExportTraceServiceResponse

from .core import redact

SIGNALS = {  # address -> kind, request, response, field that counts refused records
    "logs": ("log", ExportLogsServiceRequest, ExportLogsServiceResponse, "rejectedLogRecords"),
    "metrics": ("metric", ExportMetricsServiceRequest, ExportMetricsServiceResponse, "rejectedDataPoints"),
    "traces": ("span", ExportTraceServiceRequest, ExportTraceServiceResponse, "rejectedSpans"),
}
LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL", "UNSET")
MAX_BODY, MAX_RAW, MAX_LABELS, MAX_LABEL_BYTES, MAX_BUCKETS, MAX_DEPTH = 8000, 64_000, 20, 2000, 200, 30
MAX_PARTS = 200_000         # objects, lists and numbers in lists in one request: small in the request, large in memory
MAX_EXPANDED = 16_000_000   # bytes of all records together, each with its own copy of the resource, as they are stored
BATCH_ROWS, BATCH_BYTES = 2000, 3_000_000  # so much is held and stored at a time
FUTURE = timedelta(minutes=10)
OLDEST = datetime(2000, 1, 1, tzinfo=timezone.utc)
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
ZERO = re.compile(r"^0+$")
_UNSTORABLE = re.compile("[\x00\ud800-\udfff]")
_SENSITIVE = re.compile(r"passw|secret|token|api[_.-]?key|authorization|cookie|credential", re.I)


class Malformed(Exception):
    """The whole request cannot be read."""


class TooLarge(Exception):
    """The request would need too much memory or storage. The text is a short reason code."""


class Refused(Exception):
    """One record cannot be used. The text is a short reason code."""


# ---------- reading the request ----------

def _parts(desc, body: bytes) -> int:
    """Counts the messages and the numbers in lists of a protobuf request without building them: two bytes can become an object of several hundred."""
    todo, n = [(*_children(desc), 0, len(body))], 0

    def count(more: int) -> None:
        nonlocal n
        n += more
        if n > MAX_PARTS:
            raise TooLarge("request_too_complex")

    def varint(i: int, end: int) -> tuple[int, int]:
        value = shift = 0
        while i < end and shift < 70:
            b = body[i]
            i += 1
            value |= (b & 127) << shift
            if b < 128:
                return value, i
            shift += 7
        raise Malformed("The body is not a valid OTLP protobuf message.")

    while todo:
        kids, lists, i, end = todo.pop()
        while i < end:
            tag, i = varint(i, end)
            wire, width = tag & 7, lists.get(tag >> 3)
            if width and wire != 2:
                count(1)
            if wire == 0:
                _, i = varint(i, end)
            elif wire == 1:
                i += 8
            elif wire == 5:
                i += 4
            elif wire == 2:
                size, i = varint(i, end)
                sub = kids.get(tag >> 3)
                if width:
                    count(size // width)
                if sub is not None:
                    count(1)
                    if size:
                        todo.append((*_children(sub), i, i + size))
                i += size
            else:
                raise Malformed("The body is not a valid OTLP protobuf message.")
            if i > end:
                raise Malformed("The body is not a valid OTLP protobuf message.")
    return n


@lru_cache(maxsize=None)
def _children(desc) -> tuple[dict, dict]:
    """Field numbers of the messages inside this one, and of its lists of numbers with the fewest bytes that one entry needs."""
    fixed = {FD.TYPE_DOUBLE: 8, FD.TYPE_FIXED64: 8, FD.TYPE_SFIXED64: 8, FD.TYPE_FLOAT: 4, FD.TYPE_FIXED32: 4, FD.TYPE_SFIXED32: 4}
    return {f.number: f.message_type for f in desc.fields if f.message_type is not None}, {f.number: fixed.get(f.type, 1) for f in desc.fields if f.message_type is None and f.is_repeated}


def decode(signal: str, body: bytes, as_json: bool) -> dict:
    if as_json:
        if body.count(b"{") + body.count(b"[") > MAX_PARTS:
            raise TooLarge("request_too_complex")
        try:
            data = json.loads(body)
        except (ValueError, RecursionError) as e:
            raise Malformed("The body is not valid JSON.") from e
        if not isinstance(data, dict):
            raise Malformed("The body must be a JSON object.")
        return data
    msg = SIGNALS[signal][1]()
    _parts(msg.DESCRIPTOR, body)
    try:
        msg.ParseFromString(body)
        data = MessageToDict(msg, use_integers_for_enums=True)
    except (DecodeError, ValueError, RecursionError) as e:
        raise Malformed("The body is not a valid OTLP protobuf message.") from e
    _ids_to_hex(data)
    return data


def _ids_to_hex(x: Any) -> None:
    """Protobuf's own JSON form writes ids in base64; OTLP JSON uses hex."""
    if isinstance(x, dict):
        for k, v in x.items():
            if k in ("traceId", "spanId", "parentSpanId") and isinstance(v, str):
                x[k] = base64.b64decode(v).hex()
            else:
                _ids_to_hex(v)
    elif isinstance(x, list):
        for v in x:
            _ids_to_hex(v)


def response(signal: str, refused: int, message: str, as_json: bool) -> bytes:
    field = SIGNALS[signal][3]
    body = {"partialSuccess": {field: str(refused), "errorMessage": message}} if refused else {}
    if as_json:
        return json.dumps(body).encode()
    msg = SIGNALS[signal][2]()
    if refused:
        setattr(msg.partial_success, re.sub(r"([A-Z])", r"_\1", field).lower(), refused)
        msg.partial_success.error_message = message
    return msg.SerializeToString()


# ---------- small helpers ----------

def clean(x: Any, notes: set[str], depth: int = 0) -> Any:
    """A copy that the database can store. The only change is to characters and numbers that it cannot hold, and that is noted."""
    if depth > MAX_DEPTH:
        raise Refused("too_deep")
    if isinstance(x, str):
        y = _UNSTORABLE.sub("\ufffd", x)
        if y != x:
            notes.add("characters_replaced")
        return y
    if isinstance(x, float) and not math.isfinite(x):
        return str(x)
    if isinstance(x, dict):
        return {clean(str(k), notes, depth + 1): clean(v, notes, depth + 1) for k, v in x.items()}
    if isinstance(x, list):
        return [clean(v, notes, depth + 1) for v in x]
    return x


def hide(x: Any, key: str = "") -> Any:
    """Redacts every text in a structure, and any text whose name says that it is a secret."""
    if isinstance(x, str):
        return "[REDACTED]" if x and _SENSITIVE.search(key) else redact(x)
    if isinstance(x, dict):
        if isinstance(x.get("key"), str) and "value" in x:  # an OTLP attribute
            return {**x, "value": hide(x["value"], x["key"])}
        return {k: hide(v, f"{key}.{k}" if _SENSITIVE.search(key) else str(k)) for k, v in x.items()}
    if isinstance(x, list):
        return [hide(v, key) for v in x]
    return x


def plain(v: Any, depth: int = 0) -> Any:
    """An OTLP AnyValue as an ordinary value."""
    if depth > MAX_DEPTH:
        raise Refused("too_deep")
    if not isinstance(v, dict):
        return v
    if "intValue" in v:
        try:
            return int(v["intValue"])
        except (TypeError, ValueError):
            return str(v["intValue"])
    for k in ("stringValue", "boolValue", "doubleValue", "bytesValue"):
        if k in v:
            return v[k]
    if isinstance(a := v.get("arrayValue"), dict):
        return [plain(i, depth + 1) for i in a.get("values") or []] if isinstance(a.get("values") or [], list) else None
    if isinstance(a := v.get("kvlistValue"), dict):
        return attributes(a.get("values"), set(), depth + 1)
    return None


def attributes(x: Any, issues: set[str], depth: int = 0) -> dict:
    if x is None:
        return {}
    if not isinstance(x, list):
        issues.add("attributes_malformed")
        return {}
    out = {}
    for a in x:
        if isinstance(a, dict) and isinstance(a.get("key"), str) and a["key"]:
            out[a["key"][:200]] = plain(a.get("value"), depth)
        else:
            issues.add("attributes_malformed")
    return out


def _nanos(v: Any) -> int | None:
    """None when absent; -1 when unreadable."""
    if v in (None, "", 0, "0"):
        return None
    if isinstance(v, bool) or not isinstance(v, (int, str)):
        return -1
    try:
        n = int(v)
    except ValueError:
        return -1
    return n if 0 < n < 2**63 else -1


def event_time(rec: dict, fields: tuple[str, ...], now: datetime, issues: set[str]) -> datetime:
    """The first usable time. Otherwise the time of arrival, and the record says so."""
    for i, f in enumerate(fields):
        n = _nanos(rec.get(f))
        if n is None:
            continue
        t = EPOCH + timedelta(microseconds=n // 1000) if n > 0 else None
        if t is None or t < OLDEST:
            issues.add("timestamp_invalid")
        elif t > now + FUTURE:
            issues.add("timestamp_future")
        else:
            if i:
                issues.add("timestamp_from_observed")
            return t
    if not issues & {"timestamp_invalid", "timestamp_future"}:
        issues.add("timestamp_missing")
    issues.add("timestamp_is_arrival_time")
    return now


def _hex(v: Any, size: int) -> str | None:
    """None when absent, "" when unreadable."""
    if v in (None, ""):
        return None
    s = v.lower() if isinstance(v, str) else ""
    return s if re.fullmatch(rf"[0-9a-f]{{{size}}}", s) and not ZERO.match(s) else ""


def _number(v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise Refused("value_missing" if v is None else "value_invalid")
    try:
        f = float(v)
    except (ValueError, OverflowError):
        raise Refused("value_invalid") from None
    if not math.isfinite(f):
        raise Refused("value_not_finite")
    return f


def severity(rec: dict, issues: set[str]) -> str:
    n = rec.get("severityNumber")
    if isinstance(n, str) and (m := re.fullmatch(r"SEVERITY_NUMBER_(TRACE|DEBUG|INFO|WARN|ERROR|FATAL)\d?", n)):
        return {"TRACE": "DEBUG", "WARN": "WARNING", "FATAL": "CRITICAL"}.get(m[1], m[1])
    if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 24:
        return ("DEBUG", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")[(n - 1) // 4]
    t = str(rec.get("severityText") or "").strip().upper()
    for names, level in ((("TRACE", "DEBUG"), "DEBUG"), (("INFO", "NOTICE", "INFORMATION"), "INFO"), (("WARN", "WARNING"), "WARNING"), (("ERR", "ERROR"), "ERROR"), (("FATAL", "CRITICAL", "CRIT", "ALERT", "EMERGENCY", "PANIC"), "CRITICAL")):
        if t in names:
            return level
    issues.add("severity_unknown" if t or n else "severity_missing")
    return "UNSET"


# ---------- walking through the request ----------
_SHAPE = {"logs": ("resourceLogs", "scopeLogs", "logRecords"), "metrics": ("resourceMetrics", "scopeMetrics", "metrics"), "traces": ("resourceSpans", "scopeSpans", "spans")}
_POINTS = ("gauge", "sum", "histogram", "summary", "exponentialHistogram")


def _list(parent: dict, key: str) -> Iterator[Any]:
    """The entries of a list; None stands for something that is not what it should be."""
    v = parent.get(key)
    if v is None:
        return
    if not isinstance(v, list):
        yield None
        return
    for i in v:
        yield i if isinstance(i, dict) else None


def records(signal: str, data: dict) -> Iterator[tuple[dict, dict, dict | None]]:
    """(resource, scope, record); the record is None where the structure is broken."""
    outer, middle, inner = _SHAPE[signal]
    if outer not in data and data:
        raise Malformed(f"Expected '{outer}' at the top level.")
    for r in _list(data, outer):
        if r is None:
            yield {}, {}, None
            continue
        resource = r.get("resource") if isinstance(r.get("resource"), dict) else {}
        for s in _list(r, middle):
            if s is None:
                yield resource, {}, None
                continue
            scope = s.get("scope") if isinstance(s.get("scope"), dict) else {}
            for rec in _list(s, inner):
                if rec is None or signal != "metrics":
                    yield resource, scope, rec
                    continue
                kind = next((k for k in _POINTS if isinstance(rec.get(k), dict)), None)
                if kind is None:
                    yield resource, scope, None
                    continue
                data_ = rec[kind]
                head = {k: v for k, v in rec.items() if k != kind} | {"type": kind} | {k: v for k, v in data_.items() if k != "dataPoints"}
                for p in _list(data_, "dataPoints"):
                    yield resource, scope, None if p is None else {"metric": head, "point": p}


# ---------- one record ----------

def _log(rec: dict, now: datetime, issues: set[str]) -> dict:
    attrs = attributes(rec.get("attributes"), issues)
    body = plain(rec.get("body"))
    text = body if isinstance(body, str) else "" if body is None else json.dumps(body, ensure_ascii=False)
    if not text.strip():
        text = str(attrs.get("exception.message") or attrs.get("exception.type") or rec.get("eventName") or "")
        if not text:
            raise Refused("log_without_text")
        issues.add("body_missing")
    if len(text) > MAX_BODY:
        text = text[:MAX_BODY]
        issues.add("body_shortened")
    out = {"ts": event_time(rec, ("timeUnixNano", "observedTimeUnixNano"), now, issues), "body": redact(text), "severity": severity(rec, issues), "attributes": hide(attrs)}
    for f, size, col in (("traceId", 32, "trace_id"), ("spanId", 16, "span_id")):
        v = _hex(rec.get(f), size)
        if v == "":
            issues.add(f"{col}_invalid")
        out[col] = v or None
    return out


def _span(rec: dict, now: datetime, issues: set[str]) -> dict:
    trace_id, span_id, parent = _hex(rec.get("traceId"), 32), _hex(rec.get("spanId"), 16), _hex(rec.get("parentSpanId"), 16)
    if not trace_id or not span_id:
        raise Refused("span_without_valid_ids")
    if parent == "" and not ZERO.match(str(rec.get("parentSpanId"))):  # all zeros is a way of saying "no parent"
        issues.add("parent_span_id_invalid")
    name = rec.get("name") if isinstance(rec.get("name"), str) else ""
    if not name.strip():
        name = "unnamed"
        issues.add("name_missing")
    start, end = _nanos(rec.get("startTimeUnixNano")), _nanos(rec.get("endTimeUnixNano"))
    duration = (end - start) / 1e6 if start and end and 0 < start <= end else None
    if duration is None:
        issues.add("duration_unknown")
    attrs = attributes(rec.get("attributes"), issues)
    for ev in _list(rec, "events"):
        if ev and ev.get("name") == "exception":
            for k, v in attributes(ev.get("attributes"), issues).items():
                attrs.setdefault(k, v)
    st = rec.get("status") if isinstance(rec.get("status"), dict) else {}
    status = {1: "ok", 2: "error", "STATUS_CODE_OK": "ok", "STATUS_CODE_ERROR": "error"}.get(st.get("code") if isinstance(st.get("code"), (int, str)) else 0, "unset")
    if isinstance(st.get("message"), str) and st["message"]:
        attrs.setdefault("status.message", st["message"])
    kinds = ("", "internal", "server", "client", "producer", "consumer")
    k = rec.get("kind")
    attrs["span.kind"] = kinds[k] if isinstance(k, int) and 0 < k < 6 else str(k or "").removeprefix("SPAN_KIND_").lower()
    return {"ts": event_time(rec, ("startTimeUnixNano",), now, issues), "trace_id": trace_id, "span_id": span_id, "parent_span_id": parent or None,
            "name": redact(name[:300]), "status": status, "duration_ms": duration, "attributes": hide(attrs)}


def _metric(rec: dict, now: datetime, issues: set[str]) -> dict:
    head, p = rec["metric"], rec["point"]
    name, kind = head.get("name"), head["type"]
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][\w.:/\-]{0,199}", name):
        raise Refused("metric_name_invalid")
    if kind == "exponentialHistogram":
        raise Refused("metric_type_not_supported")
    if isinstance(p.get("flags"), int) and p["flags"] & 1:
        raise Refused("no_recorded_value")  # the sender says that the series stopped
    labels = attributes(p.get("attributes"), issues)
    if len(labels) > MAX_LABELS:
        raise Refused("too_many_labels")
    if any(len(str(v)) > 300 for v in labels.values()):
        raise Refused("label_too_long")
    if len(json.dumps(labels, ensure_ascii=False).encode()) > MAX_LABEL_BYTES:
        raise Refused("labels_too_large")
    delta = head.get("aggregationTemporality") in (1, "AGGREGATION_TEMPORALITY_DELTA")
    detail = None
    if kind in ("gauge", "sum"):
        value = _number(p["asDouble"] if "asDouble" in p else p.get("asInt"))
        type_ = "gauge" if kind == "gauge" or (not delta and not head.get("isMonotonic")) else "delta" if delta else "counter"
    else:
        count, total = _number(p.get("count", 0)), _number(p.get("sum", 0))
        value, detail = total, {"count": count, "sum": total}
        type_ = "summary" if kind == "summary" else "histogram_delta" if delta else "histogram"
        if kind == "histogram":
            bounds, counts = p.get("explicitBounds") or [], p.get("bucketCounts") or []
            if not isinstance(bounds, list) or not isinstance(counts, list) or len(counts) > MAX_BUCKETS or (counts and len(counts) != len(bounds) + 1):
                raise Refused("histogram_invalid")
            detail |= {"bounds": [_number(b) for b in bounds], "buckets": [_number(c) for c in counts]}
    unit = head.get("unit") if isinstance(head.get("unit"), str) else ""
    return {"ts": event_time(p, ("timeUnixNano",), now, issues), "name": name, "value": value, "detail": detail, "attributes": hide(labels), "type": type_, "unit": redact(unit[:40])}


def _length(x: Any) -> int:
    try:
        return len(json.dumps(x, ensure_ascii=False).encode(errors="replace"))
    except RecursionError:
        raise Refused("too_deep") from None


def _head(resource: dict, conn: dict) -> dict:
    """What all records of one resource have in common. It is worked out once, because one resource can belong to thousands of records."""
    issues: set[str] = set()
    try:
        resource = clean(resource, issues)
        text = json.dumps(resource, sort_keys=True, ensure_ascii=False)
        size = len(text.encode())
        if size > MAX_RAW:
            raise Refused("record_too_large")
        res = attributes(resource.get("attributes"), issues)
        claimed = res.get("aegis.org_id")
        if claimed is not None and str(claimed) != str(conn["org_id"]):
            raise Refused("organization_mismatch")
        env = res.get("deployment.environment.name", res.get("deployment.environment"))
        if env not in (None, "") and str(env).strip().lower() != conn["environment"]:
            raise Refused("environment_mismatch")
        service = str(res.get("service.name") or "").strip().lower()
        if not service or service.startswith("unknown_service"):
            issues.add("service_missing")
            service = service or "unknown"
        shown = hide(resource)
        if shown != resource:
            issues.add("secrets_hidden")
        return {"issues": issues, "text": text, "size": size, "service": service, "resource": shown}
    except Refused as e:
        return {"refused": str(e)}
    except (TypeError, ValueError, KeyError, AttributeError, OverflowError, RecursionError):
        return {"refused": "malformed_record"}


def normalize(signal: str, resource: dict, scope: dict, rec: dict | None, conn: dict, now: datetime, head: dict | None = None, size: int | None = None) -> dict:
    """One row of telemetry_records without id, org and connection, or Refused. `conn` is the sender's connection: it alone decides the owner."""
    if rec is None:
        raise Refused("malformed_record")
    head = head or _head(resource, conn)
    if "refused" in head:
        raise Refused(head["refused"])
    issues, service = set(head["issues"]), head["service"]
    if head["size"] + (_length([scope, rec]) if size is None else size) > MAX_RAW:  # known before any more work is done
        raise Refused("record_too_large")
    raw = clean({"scope": scope, "record": rec} if scope else {"record": rec}, issues)
    text = f"[{head['text']}, {json.dumps(raw, sort_keys=True, ensure_ascii=False)}]"
    size = len(text.encode())
    if size > MAX_RAW:
        raise Refused("record_too_large")
    out = {"log": _log, "span": _span, "metric": _metric}[SIGNALS[signal][0]](raw["record"], now, issues)
    if out.get("type"):
        out["series"] = hashlib.sha256(json.dumps([service, out["name"], out["type"], attributes(raw["record"]["point"].get("attributes"), set())], sort_keys=True).encode()).hexdigest()[:32]
    # Without its own time, a repeated line cannot be told from a second event, so it is never treated as a duplicate.
    salt = str(now.timestamp()) if "timestamp_is_arrival_time" in issues else ""
    # Secrets are replaced before anything is stored, and the record says so. The fingerprint is made from what arrived.
    shown = hide(raw)
    if shown != raw:
        issues.add("secrets_hidden")
    return {"name": "", "body": ""} | out | {"kind": SIGNALS[signal][0], "service": redact(service[:120]), "resource": head["resource"], "raw": shown, "issues": sorted(issues),
            "fingerprint": hashlib.sha256((text + salt).encode()).hexdigest()[:32], "salted": bool(salt), "size": size}


def batches(signal: str, data: dict, conn: dict, now: datetime) -> Iterator[tuple[list[dict], list[tuple[str, str]]]]:
    """(rows, refused) a part at a time; refused holds (reason, redacted example). TooLarge when all records together exceed MAX_EXPANDED."""
    rows, refused, held, total, last, head = [], [], 0, 0, None, {}
    shown: set[str] = set()  # one example per reason is enough
    for n, (resource, scope, rec) in enumerate(records(signal, data)):
        try:
            if resource is not last:
                last, head = resource, _head(resource, conn)
            # Counted before the record is worked on, so that refused records count too: a large scope can belong to thousands of them.
            size = _length([scope, rec]) if rec is not None and "refused" not in head else 0
            total += head.get("size", 0) + size
            if total > MAX_EXPANDED:
                raise TooLarge("request_expands_too_much")
            row = normalize(signal, resource, scope, rec, conn, now, head, size)
            held += row.pop("size")
            if row.pop("salted"):
                row["fingerprint"] = hashlib.sha256(f"{row['fingerprint']}{n}".encode()).hexdigest()[:32]
            rows.append(row)
        except Refused as e:
            reason = str(e)
            refused.append((reason, "" if reason in shown else example(rec)))
            shown.add(reason)
        except (TypeError, ValueError, KeyError, AttributeError, OverflowError, RecursionError):
            refused.append(("malformed_record", "" if "malformed_record" in shown else example(rec)))
            shown.add("malformed_record")
        if len(rows) >= BATCH_ROWS or held >= BATCH_BYTES:
            yield rows, refused
            rows, refused, held = [], [], 0
    if rows or refused:
        yield rows, refused


def normalize_all(signal: str, data: dict, conn: dict, now: datetime) -> tuple[list[dict], list[tuple[str, str]]]:
    rows, refused = [], []
    for a, b in batches(signal, data, conn, now):
        rows += a
        refused += b
    return rows, refused


def example(rec: Any) -> str:
    try:
        return json.dumps(hide(clean(rec, set())), ensure_ascii=False)[:600]
    except (Refused, TypeError, ValueError, RecursionError):
        return ""
