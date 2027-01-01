"""Runs a sealed set of unseen variants through AEGIS, once. Data goes in over the normal intake.

    python lab/benchmark/unseen.py unseen-variants.sealed --api http://localhost:8000 --db postgresql://... --out result.jsonl
    python lab/benchmark/unseen.py --known --api ... --db ... --out rehearsal.jsonl     the known scenarios, to test this program

It compares the file with the committed checksums first and stops if anything differs. It never replaces an earlier result."""
import argparse
import gzip
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from aegis import Company  # noqa: E402
from render import render  # noqa: E402
from score import table  # noqa: E402
from seal import SUMS, sha, verify  # noqa: E402

INTERVAL_S = 15  # between two readings in the rendered data


def send(c: Company, signal: str, body: dict) -> None:
    for _ in range(20):
        r = c.web.post(f"/api/otlp/v1/{signal}", json=body, headers={"authorization": f"Bearer {c.key}"})
        if r.status_code != 429:
            break
        time.sleep(float(r.headers.get("retry-after", 1)))
    if r.status_code != 200 or r.json().get("partialSuccess"):
        raise RuntimeError(f"the intake answered {r.status_code}: {r.text[:300]}")


def one(api: str, db: str, n: int, s: dict) -> dict:
    c = Company(api, n, "benchmark")
    start = (datetime.now(timezone.utc) - timedelta(seconds=s["incident_s"] + 600)).replace(microsecond=0)
    for signal, bodies in render(s, int(start.timestamp()) * 1_000_000_000, "benchmark").items():
        for b in bodies:
            send(c, signal, b)
    return {"run": s["id"], "basedOn": s["based_on"], "title": s["title"]} | c.judge(db, start.isoformat(), (start + timedelta(seconds=s["incident_s"])).isoformat(), s["expected"], INTERVAL_S)


def main() -> None:
    p = argparse.ArgumentParser(description="Runs unseen variants once.")
    p.add_argument("file", nargs="?", type=Path)
    p.add_argument("--known", action="store_true")
    for a in ("--api", "--db"):
        p.add_argument(a, required=True)
    p.add_argument("--out", required=True, type=Path)
    a = p.parse_args()
    if a.known == bool(a.file):
        sys.exit("Either a sealed file or --known.")
    if a.known:
        scenarios, label = json.loads((HERE / "scenarios.json").read_text(encoding="utf-8"))["scenarios"], "known scenarios"
    else:
        wanted = sha(a.file.read_bytes())
        entry = next((e for e in json.loads(SUMS.read_text(encoding="utf-8"))["sets"] if e["file_sha256"] == wanted), None)
        if wrong := verify(a.file, entry) if entry else ["No checksum fits to this file. It must not be used."]:
            sys.exit("\n".join(wrong))
        scenarios = json.loads(gzip.decompress(a.file.read_bytes()))["scenarios"]
        label = f"unseen variants, {'independent' if entry['independent'] else 'NOT independent'} ({entry['author']}), sealed {entry['sealed_at']}, file {wanted}"
    results = []
    with a.out.open("x", encoding="utf-8") as f:
        f.write(json.dumps({"set": label, "started": datetime.now(timezone.utc).isoformat(timespec="seconds"), "count": len(scenarios)}) + "\n")
        for n, s in enumerate(sorted(scenarios, key=lambda s: (s["based_on"], s["id"]))):
            try:
                r = one(a.api, a.db, n, s)
                results.append(r)
            except Exception as e:  # a run that could not be done is written down as well, and never silently left out
                r = {"run": s["id"], "basedOn": s["based_on"], "notDone": f"{type(e).__name__}: {e}"}
            f.write(json.dumps(r) + "\n")
            f.flush()
            print(r["run"], r.get("notDone") or {k: v["ok"] for k, v in r["checks"].items()}, flush=True)
    print(f"\n{label}: {len(results)} of {len(scenarios)} done\n{table(results)}")


if __name__ == "__main__":
    main()
