"""Seals the unseen benchmark variants, so that nobody can adapt AEGIS to them. Standard library only.

    python lab/benchmark/seal.py --pack my-variants/*.json --author independent    a teammate's own variants (preferred)
    python lab/benchmark/seal.py --generate                                        fallback: 20 variants from a secret random number
    python lab/benchmark/seal.py --verify unseen-variants.sealed                   compares a sealed file with the checksums

It writes the sealed file and `unseen-checksums.json`. Only the checksums belong in the repository. It never prints what is inside."""
import argparse
import gzip
import hashlib
import json
import random
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from scenario import expected, is_db, problems, reaches_requests, walk  # noqa: E402

SUMS = HERE / "unseen-checksums.json"
WORDS = ("account", "address", "basket", "billing", "booking", "catalog", "coupon", "customer", "delivery", "document", "email", "invoice", "ledger", "loyalty", "media", "pricing", "profile", "report", "review",
         "search", "session", "shipping", "stock", "tax", "ticket", "warehouse")
ENDS = ("-service", "-api", "-worker", "")
DATABASES = ("postgresql", "mysql", "mongodb", "redis", "mariadb")


def draw(rnd: random.Random, n: int) -> dict:
    """One variant of scenario n. The ranges are in README.md; the drawn values are not shown anywhere."""
    words, dbs = rnd.sample(WORDS, len(WORDS)), rnd.sample(DATABASES, len(DATABASES))
    name = lambda: words.pop() + rnd.choice(ENDS)

    def tree(depth: int) -> dict:
        out = {name(): tree(depth - 1) for _ in range(rnd.choice((1, 1, 2)))} if depth > 0 else {}
        if dbs and rnd.random() < 0.35:
            out["db:" + dbs.pop()] = {}
        return out

    entry = rnd.choice(("web-gateway", "public-api", "edge-proxy", "mobile-backend"))
    every = rnd.uniform(1.0, 4.0)
    routes = {"/" + words.pop(): {"every_s": every, "tree": {entry: tree(rnd.choice((2, 2, 3)))}}}
    if n == 8 or rnd.random() < 0.3:
        routes["/" + words.pop()] = {"every_s": rnd.uniform(1.0, 4.0), "tree": {entry: tree(rnd.choice((1, 2)))}}
    if n == 5 and not any(is_db(x) for x, _ in walk(routes[next(iter(routes))]["tree"])):
        next(iter(next(iter(routes.values()))["tree"][entry].values()))["db:" + dbs.pop()] = {}
    first, *more = routes
    places = lambda path, db=False, least=1: [x for x, above in walk(routes[path]["tree"]) if is_db(x) == db and len(above) >= least]
    incident = rnd.randrange(240, 601)
    f = lambda service, kind, **x: {"service": service, "kind": kind, "from_s": 0, "to_s": incident, **x}
    slow, share = round(rnd.uniform(250, 2000)), round(rnd.uniform(0.15, 1), 2)
    faults, enough = [], True
    if n == 2:
        faults = [f(rnd.choice(places(first, least=0)), "slow", extra_ms=slow, share=round(rnd.uniform(0.5, 1), 2))]
    elif n == 3:
        faults = [f(rnd.choice(places(first, least=0)), "errors", share=share)]
    elif n == 4:
        faults = [f(rnd.choice(places(first)), "down")]
    elif n == 5:
        kind = rnd.choice(("down", "errors", "slow"))
        faults = [f(rnd.choice(places(first, db=True)), kind, **{"down": {}, "errors": {"share": share}, "slow": {"extra_ms": slow}}[kind])]
    elif n == 6:
        effect = rnd.random() < 0.5
        faults = [f(rnd.choice(places(first, least=0)), "cpu", level=round(rnd.uniform(0.45, 2), 2), **({"extra_ms": slow} if effect else {})) if effect or rnd.random() < 0.5 else f(rnd.choice(places(first, least=0)), "memory", level=round(rnd.uniform(0.88, 0.98), 2))]
    elif n == 7:
        deep = places(first, least=2)
        kind = rnd.choice(("slow", "errors", "down"))
        faults = [f(rnd.choice(deep), kind, **{"slow": {"extra_ms": round(rnd.uniform(5100, 8000))}, "errors": {"share": round(rnd.uniform(0.5, 1), 2)}, "down": {}}[kind])]
    elif n == 8:
        faults = [f(rnd.choice(places(p)), k, **x) for p, (k, x) in zip((first, more[0]), rnd.sample([("slow", {"extra_ms": slow}), ("errors", {"share": round(rnd.uniform(0.3, 1), 2)}), ("down", {})], 2))]
    elif n == 9:
        enough = False
        for r in routes.values():
            r["every_s"] = round(incident / rnd.uniform(1.5, 3.5) * len(routes), 1)
        if rnd.random() < 0.5:
            faults = [f(rnd.choice(places(first)), "errors", share=0.34)]
    elif n == 10:
        incident = rnd.randrange(700, 1201)
        kind = rnd.choice(("slow", "errors", "down"))
        faults = [{"service": rnd.choice(places(first)), "kind": kind, "from_s": 0, "to_s": rnd.randrange(100, 301), **{"slow": {"extra_ms": slow}, "errors": {"share": round(rnd.uniform(0.3, 1), 2)}, "down": {}}[kind]}]
    names = {x for r in routes.values() for x, _ in walk(r["tree"])}
    bad = {x["service"] for x in faults}
    gaps = []
    for x in rnd.sample(sorted(k for k in names if not is_db(k)), min(rnd.choice((0, 0, 1, 2)), len(names))):
        data = rnd.choice(("logs", "metrics", "traces"))
        begin = rnd.uniform(0, incident * 0.7)
        if data == "traces" or x in bad:  # a short gap: the answer must stay provable
            gaps.append({"service": x, "data": data, "from_s": round(begin), "to_s": round(begin + incident * rnd.uniform(0.05, 0.2))})
        else:
            gaps.append({"service": x, "data": data, "from_s": -1800, "to_s": incident})
    s = {"id": "U-" + "".join(rnd.choice("0123456789abcdef") for _ in range(24)), "title": f"Unseen variant of scenario {n}", "based_on": n, "before_s": 1800, "incident_s": incident, "enough_data": enough,
         "own_ms": {x: round(rnd.uniform(0.5, 8) if is_db(x) else rnd.uniform(1, 60), 1) for x in sorted(names)}, "routes": routes, "faults": faults,
         "noise": {k: round(rnd.uniform(0, top), 3) for k, top in (("client_errors", 0.1), ("slow_requests", 0.02), ("warnings", 0.1))}, "gaps": gaps}
    s["expected"] = expected(s)
    return s


def fair(s: dict) -> bool:
    """Is there enough to see at all? At least 12 requests are hit by every fault, except where too little data is the point."""
    if problems(s):
        return False
    if not s["enough_data"]:
        return sum(s["incident_s"] / r["every_s"] for r in s["routes"].values()) < 8
    for f in (f for f in s["faults"] if reaches_requests(f)):
        hits = sum((f["to_s"] - f["from_s"]) / r["every_s"] * f.get("share", 1) for r in s["routes"].values() if any(x == f["service"] for x, _ in walk(r["tree"])))
        if hits < 12:
            return False
    places = [{x for x, _ in walk(r["tree"])} for r in s["routes"].values()]
    return len(s["faults"]) < 2 or not any({f["service"] for f in s["faults"]} <= p for p in places)  # two problems: never in one request


def variant(rnd: random.Random, n: int) -> dict:
    for _ in range(1000):
        s = draw(rnd, n)
        if fair(s):
            return s
    raise RuntimeError(f"no usable variant of scenario {n}")


def canonical(s) -> bytes:
    return json.dumps(s, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def tools() -> dict:
    """The programs that turn a variant into data and an answer. If one changes, the variants no longer mean the same."""
    return {f: sha((HERE / f).read_bytes().replace(b"\r\n", b"\n")) for f in ("scenario.py", "render.py")}


def seal(variants: list[dict], author: str, out: Path) -> dict:
    data = gzip.compress(canonical({"format": 1, "scenarios": variants}), mtime=0)
    with out.open("xb") as f:  # never replaces an existing file
        f.write(data)
    return {"author": author, "independent": author == "independent", "count": len(variants), "sealed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "file_sha256": sha(data), "variants_sha256": sorted(sha(canonical(s)) for s in variants), "tools_sha256": tools()}


def verify(path: Path, entry: dict) -> list[str]:
    data = path.read_bytes()
    if sha(data) != entry["file_sha256"]:
        return ["The file is not the sealed one."]
    wrong = [] if sorted(sha(canonical(s)) for s in json.loads(gzip.decompress(data))["scenarios"]) == entry["variants_sha256"] else ["The variants do not fit to their checksums."]
    return wrong + [f"{f} was changed after sealing." for f, h in tools().items() if entry["tools_sha256"].get(f) != h]


def main() -> None:
    p = argparse.ArgumentParser(description="Seals the unseen benchmark variants.")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--generate", action="store_true")
    g.add_argument("--pack", nargs="+", type=Path)
    g.add_argument("--verify", type=Path)
    p.add_argument("--author", choices=("independent", "not-independent"), default="not-independent")
    p.add_argument("--out", type=Path, default=Path("unseen-variants.sealed"))
    a = p.parse_args()
    known = json.loads(SUMS.read_text(encoding="utf-8")) if SUMS.exists() else {"sets": []}
    if a.verify:
        wanted = sha(a.verify.read_bytes())
        entry = next((e for e in known["sets"] if e["file_sha256"] == wanted), None)
        wrong = verify(a.verify, entry) if entry else ["No checksum fits to this file. It must not be used."]
        sys.exit("\n".join(wrong)) if wrong else print(f"The file is unchanged: {entry['count']} variants, sealed {entry['sealed_at']}, {entry['author']}.")
        return
    if a.generate:
        rnd = random.Random(secrets.randbits(256))
        variants = [variant(rnd, n) for n in range(1, 11) for _ in range(2)]
        rnd.shuffle(variants)
        author = "sealed-generator"
    else:
        variants, bad = [json.loads(f.read_text(encoding="utf-8")) for f in a.pack], False
        for f, s in zip(a.pack, variants):
            for text in problems(s):
                bad = True
                print(f"{f}: {text}")
        if bad:
            sys.exit("Nothing was sealed. Please correct these files first.")
        author = a.author
    entry = seal(variants, author, a.out)
    known["sets"].append(entry)
    SUMS.write_text(json.dumps(known, indent=1) + "\n", encoding="utf-8")
    print(f"{entry['count']} variants sealed in {a.out}. SHA-256 of the file: {entry['file_sha256']}")
    print("Keep the file closed and outside the repository. Commit only unseen-checksums.json.")


if __name__ == "__main__":
    main()
