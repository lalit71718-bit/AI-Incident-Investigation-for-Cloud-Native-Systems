"""Cost vs telemetry size: pad one synthetic incident with realistic noise to several sizes and measure what reaches the model.

  python -m app.scaling [--sizes 15,150,1500] [--live] [--md out.md]

Offline columns (items, chars, ~tokens) are computed always. With --live and GEMINI_API_KEY it also records the REAL token counts, latency and
retries reported by Gemini, and whether the top-ranked service stayed correct. Padding is synthetic: results show cost behaviour, not accuracy."""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from . import config
from .context import select_context
from .investigate import investigate
from .model_identity import IdentityGuard, require_preflight

FIXTURES = Path(__file__).resolve().parent / "fixtures.json"
SERVICES = ["frontend", "cartservice", "emailservice", "currencyservice", "productcatalogservice", "shippingservice", "adservice"]
INFO = ["INFO request ok {}ms", "DEBUG cache lookup key={} hit", "INFO GetProduct id={} served", "INFO health check passed in {}ms", "INFO metrics flushed batch {}"]


def padded(base: dict, n: int, seed: int = 7) -> dict:
    rnd = random.Random(seed)
    items = [dict(i) for i in base["telemetry"]]
    k = 0
    while len(items) < n:
        k += 1
        t = rnd.choice(INFO).format(rnd.randint(1, 99999) * (k % 7 + 1) + k)  # distinct enough that merging cannot hide the growth
        items.append({"id": f"n{k}", "kind": "log", "service": rnd.choice(SERVICES), "ts": f"10:{rnd.randint(2, 6):02d}:{rnd.randint(0, 59):02d}", "text": f"{t} trace={rnd.getrandbits(48):x}"})
    return {**base, "telemetry": items[:max(n, len(base["telemetry"]))]}


def measure(base: dict, sizes: list[int], live: bool, investigate_fn=investigate) -> list[dict]:
    rows = []
    for n in sizes:
        inc = padded(base, n)
        full_chars = len(json.dumps(inc["telemetry"]))
        sent, ctx = select_context(inc["telemetry"])
        row = {"itemsIn": len(inc["telemetry"]), "itemsSent": ctx["itemsSent"], "fullTokensApprox": round(full_chars / 4),
               "sentTokensApprox": round(len(json.dumps(sent)) / 4), "dropped": ctx["dropped"], "collapsed": ctx["collapsed"]}
        if live:
            r = investigate_fn(inc)
            top = r["hypotheses"][0]["service"] if r["hypotheses"] else None
            row.update({"mode": r["mode"], "tokensIn": r.get("tokensIn"), "tokensOut": r.get("tokensOut"), "latencyMs": r["latencyMs"], "retries": r.get("retries", 0), "top1": top})
        rows.append(row)
    return rows


def to_markdown(rows: list[dict], live: bool, truth: str) -> str:
    h = "| Items in | Items sent | ~Tokens if everything were sent | ~Tokens sent | Dropped | Merged |"
    sep = "|---|---|---|---|---|---|"
    if live:
        h += f" Mode | Real tokens in | Real tokens out | Latency ms | Retries | Top-1 (truth {truth}) |"
        sep += "---|---|---|---|---|---|"
    out = ["# Cost vs telemetry size (synthetic padding; shows cost behaviour, not accuracy)", "", h, sep]
    for r in rows:
        line = f"| {r['itemsIn']} | {r['itemsSent']} | {r['fullTokensApprox']} | {r['sentTokensApprox']} | {r['dropped']} | {r['collapsed']} |"
        if live:
            line += f" {r['mode']} | {r['tokensIn']} | {r['tokensOut']} | {r['latencyMs']} | {r['retries']} | {r['top1']} |"
        out.append(line)
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sizes", default="15,150,1500")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--md")
    a = ap.parse_args()
    base = json.loads(FIXTURES.read_text(encoding="utf8"))[0]
    run = investigate
    if a.live and config.gemini_key():
        guard = IdentityGuard(require_preflight(config.gemini_key(), config.gemini_model())["expectedServedModel"])
        run = lambda inc: investigate(inc, on_call=guard)  # noqa: E731
    rows = measure(base, [int(x) for x in a.sizes.split(",")], a.live, run)
    md = to_markdown(rows, a.live, "paymentservice")
    if a.md:
        Path(a.md).write_text(md, encoding="utf8")
    print(md)


if __name__ == "__main__":
    main()
