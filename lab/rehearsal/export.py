"""Makes a file of the dummy shop (backend/app/rehearsal_demo/) from one recording. Usage: python lab/rehearsal/export.py RECORDING.pkl NAME

The records go through the normal intake code of AEGIS. Only fields that the investigation never reads are left out, to keep the file small.
A recording is a pickle that record.py wrote on the same computer: never open one from somebody else."""
import gzip
import json
import pickle
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app import otlp  # noqa: E402
from app.intelligence.retrieval import METRICS  # noqa: E402

FIELDS = ("kind", "service", "trace_id", "span_id", "parent_span_id", "name", "body", "severity", "status", "value", "duration_ms", "series", "detail", "issues")
KEEP = ("span.kind", "http.status_code", "http.url", "http.method", "db.system", "peer.service", "exception.type", "exception.message", "status.message", "error.type")
SETTLE_S = 5  # the first seconds of a failure are mixed: requests that began before it


def main(source: str, name: str) -> None:
    d = pickle.loads(Path(source).read_bytes())
    ms = lambda t: round(t.timestamp() * 1000, 3)
    rows, series, refused = [], {}, 0
    for at, signal, body, packing in d["rows"]:
        data = otlp.decode(signal, gzip.decompress(body) if packing == "gzip" else body, False)
        good, bad = otlp.normalize_all(signal, data, {"environment": "shop", "data_class": "synthetic"}, datetime.fromtimestamp(at, timezone.utc))
        refused += len(bad)
        for r in good:
            if r["kind"] == "metric":
                if r["name"] not in METRICS:
                    continue
                series[r["series"]] = {"series": r["series"], "service": r["service"], "name": r["name"], "type": r["type"], "unit": r["unit"], "labels": {k: v for k, v in r["attributes"].items() if k in KEEP or k == "type"}}
            a = {k: (v[:300] if isinstance(v, str) else v) for k, v in r["attributes"].items() if k in KEEP or r["kind"] == "metric" and k == "type"}
            out = {k: r[k] for k in FIELDS if r.get(k)} | {"ts": ms(r["ts"])} | ({"attributes": a} if a else {})
            if r["kind"] == "metric":
                out["value"] = r["value"]
            if r["kind"] == "log":
                out["body"] = r["body"][:300]
            rows.append(out)
    rows.sort(key=lambda r: r["ts"])
    data = {"name": name, "start": round((d["broken"] + SETTLE_S) * 1000), "end": round(d["end"] * 1000), "rows": rows, "series": list(series.values())}
    to = ROOT / "backend/app/rehearsal_demo" / f"{name}.json.gz"
    to.parent.mkdir(exist_ok=True)
    to.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode(), 9, mtime=0))
    print(f"{name}: {len(rows)} records, {refused} refused, {to.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main(*sys.argv[1:])
