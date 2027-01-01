"""Compares one answer of AEGIS with the known truth: the eight checks of section 10 of the design, each on its own. Standard library only.
There is no combined score, and nothing here is part of AEGIS."""
NAMES = ("root cause", "direct impact", "indirect impact", "evidence", "false positives", "observed signals", "recovery", "repeatability")
TOUCHED = ("direct", "indirect", "possibly affected")


def sets(got, want) -> dict:
    return {"correct": sorted(got & want), "missing": sorted(want - got), "wrong": sorted(got - want)}


def score(want: dict, analysis: dict, proof: dict, repeated: bool, interval_s: float) -> dict:
    """`ok` is None where a check does not apply to this scenario. `proof` comes from proof.py."""
    first = [p["causes"][0] for p in analysis["problems"] if p["causes"]]
    pair = lambda c: (c["service"], c["failure"])
    named, true = {pair(c): c for c in first}, {pair(c): c for c in want["causes"]}
    out = {"root cause": {"ok": (set(named) == set(true) and analysis["answer"] == want["answer"]) if true else None, "answer": analysis["answer"], "wanted": sorted(map(list, true)), "named": sorted(map(list, named))}}
    for label in ("direct", "indirect"):
        rows = lambda c: {x["service"] for x in c["impact"] if x["label"] == label}
        per = {"/".join(k): sets(rows(named[k]) if k in named else set(), set(c[label])) for k, c in true.items()}
        per |= {"/".join(k): sets(rows(c), set()) for k, c in named.items() if k not in true}
        out[f"{label} impact"] = {"ok": all(not x["missing"] and not x["wrong"] for x in per.values()) if true else None, "perCause": per}
    out["evidence"] = {"ok": not proof["wrong"] and proof["checked"] > 0, "checked": proof["checked"], "wrong": proof["wrong"]}
    healthy = set(want["unaffected"])
    called = {s["service"] for s in analysis["services"] if s["status"] == "abnormal"} | {x["service"] for c in first for x in c["impact"] if x["label"] in TOUCHED} | {c["service"] for c in first}
    invented = sorted(map(list, set(named) if not true else set()))
    out["false positives"] = {"ok": not invented and not called & healthy and (bool(true) or analysis["answer"] == want["answer"]), "causeWithoutOne": invented, "healthyServicesCalledAffected": sorted(called & healthy), "answer": analysis["answer"], "wantedAnswer": want["answer"]}
    seen, asked = {(o["service"], o["signal"]) for o in analysis["observed"]}, {(o["service"], o["signal"]) for o in want["observed"]}
    out["observed signals"] = {"ok": asked <= seen if asked else None, "missing": sorted(map(list, asked - seen)), "alsoObserved": sorted(map(list, seen - asked))}
    back, real = analysis["timeline"]["recovery"], want["recovery_s"]
    if real is None:
        out["recovery"] = {"ok": None if back["status"] != "recovered" else False, "status": back["status"]}
    else:
        off = None if back["secondsAfterStart"] is None else round(back["secondsAfterStart"] - real, 1)
        out["recovery"] = {"ok": back["status"] == "recovered" and off is not None and abs(off) <= 2 * interval_s, "status": back["status"], "realSeconds": real, "seconds": back["secondsAfterStart"], "difference": off, "allowed": 2 * interval_s}
    out["repeatability"] = {"ok": repeated}
    assert tuple(out) == NAMES
    return out


def table(results: list[dict]) -> str:
    """One line for each check: passed, of how many, and which runs missed it."""
    rows = ["| Check | Passed | Not passed |", "|---|---|---|"]
    for n in NAMES:
        r = [(x["run"], x["checks"][n]["ok"]) for x in results if x["checks"][n]["ok"] is not None]
        rows.append(f"| {n[0].upper() + n[1:]} | {sum(ok for _, ok in r)} of {len(r)} | {', '.join(k for k, ok in r if not ok) or 'none'} |")
    return "\n".join(rows)
