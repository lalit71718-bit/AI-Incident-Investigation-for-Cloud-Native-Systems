"""Benchmark A: the 13 known runs of Step 1, which are kept outside this repository.

  python -m app.known_benchmark --bench DIR --out result.json [--answer-report FILE]                offline rules only, no request
  python -m app.known_benchmark --bench DIR --out result.json --gemini (--free-tier-confirmed-by-owner | --paid-tier-confirmed-by-owner) [--answer-report FILE]

DIR holds known/runs, known/proof, known.sha256, validity.json and validity.sha256. The checksum lists are compared before and after every pass.
Every Gemini request and every retry goes through Meter, which stops the run before a limit would be passed. The limits can be lowered, never raised.
A run that stops for any reason is INCOMPLETE and holds no accuracy figures. Held-out runs are refused.

Results are reported per group (validity.json, decided before any scoring): valid core runs are the headline, valid extra runs have their own table,
inconclusive runs are described but never called correct or incorrect, and invalid runs are not sent. Repeated passes are not new scenarios.
The engine receives observations only (isolation.py), without the numeric "baseline", because the app's database does not keep it either.
Correct answers go only to --answer-report."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import statistics
import sys
import time
import traceback
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx

from . import config
from .baseline import baseline_raw
from .evaluate import stopped_report
from .gemini import call_gemini
from .investigate import investigate
from .isolation import engine_input, write_answer_report
from .model_identity import APPROVED_MODEL, IdentityGuard, ModelIdentityError, answer_failure, from_rest, require_preflight, require_verified, summarize_identity
from .scoring import citation_validity, norm_service, rank_of

REPO = Path(__file__).resolve().parent.parent.parent
VALIDITY_SHA256 = "0a4c3c7873fa2a1a0fc96c5614851203fe2613240a963931e7d8ac0c3ecbaa77"  # the groups were fixed on 25 December 2026, before any scoring
PASSES = 3
LIMITS = {"requests": 123, "usd": 1.00, "minutes": 40}  # approved ceilings for the whole run, preflights and retries included
FAILURES_IN_A_ROW = 3
TIERS = {  # what the owner of the Gemini project states; no response of Google shows it, so AEGIS cannot verify it
    "free": "Free Tier, stated by the owner, not verified by AEGIS. Google may use the content sent to improve its products. The amount is what the paid tier would charge.",
    "paid": "Paid Tier, stated by the owner, not verified by AEGIS.",
}
GAP_S = 5.0

# Money is counted in whole units of $0.0000001, so sums are exact. Standard paid tier of the approved model, read on 25 December 2026:
# https://ai.google.dev/gemini-api/docs/pricing  $0.30 per million input tokens, $2.50 per million output tokens "including thinking tokens"
UNITS = 10_000_000
IN_UNITS, OUT_UNITS = 3, 25
MAX_OUTPUT_TOKENS = 65_536  # the model's limit for output and thinking together

GROUPS = {("valid", "core"): "headline", ("valid", "extra"): "extra", ("inconclusive", "core"): "inconclusive", ("inconclusive", "extra"): "inconclusive",
          ("invalid", "core"): "excluded", ("invalid", "extra"): "excluded"}
ANSWER_FIELDS = ("groundTruth", "rootCauseService", "faultId", "alsoAcceptable")
PUBLIC = ("pass", "id", "group", "gemini", "combined", "offlineLive", "offlineNotLive", "simplePrompt", "servicesInData", "latencyMs", "reconsidered", "geminiCalls")
PUBLIC_LINE = ("source", "rank", "rankAcceptable", "missReason", "failure", "confidence", "check7", "evidenceRefs", "evidenceValid")


class EvidenceError(Exception):
    """The evidence is not the recorded one, so nothing is scored."""


class Stop(ModelIdentityError):
    """A safety rule ended the run. A subclass of ModelIdentityError, because the engine never hides that one behind the offline rules."""


# ---------- evidence ----------
def check_files(listing: Path, folder: Path) -> set[str]:
    names = set()
    for line in listing.read_text(encoding="utf8").splitlines():
        if not line.strip() or line.startswith("#") or re.fullmatch(r"\d{4}-\d\d-\d\dT[\d:]+Z", line):
            continue  # a comment, or the time at which the list was sealed
        m = re.fullmatch(r"([0-9a-f]{64}) [ *](.+)", line)
        if not m:
            raise EvidenceError(f"{listing.name} has a line that is not a checksum; nothing was scored.")
        digest, name = m.groups()
        f = folder / name
        if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != digest:
            raise EvidenceError(f"{name} is missing or differs from {listing.name}; nothing was scored.")
        names.add(name)
    return names


def check_evidence(bench: Path, repo: Path) -> set[str]:
    """Every list, those in the repository included: a run and the list next to it cannot be changed together unnoticed."""
    check_files(repo / "docs/benchmarks/original-runs.sha256", repo)
    listed = check_files(repo / "docs/benchmarks/known-runs.sha256", bench / "known")
    if check_files(bench / "known.sha256", bench / "known") != listed:
        raise EvidenceError("known.sha256 differs from the list in the repository; nothing was scored.")
    check_files(bench / "validity.sha256", bench)
    if hashlib.sha256((bench / "validity.json").read_bytes()).hexdigest() != VALIDITY_SHA256:
        raise EvidenceError("validity.json is not the one decided before scoring; nothing was scored.")
    return listed


def load_cases(bench: Path, repo: Path) -> list[dict]:
    listed = check_evidence(bench, repo)
    validity = json.loads((bench / "validity.json").read_text(encoding="utf8"))["new"]
    flags = {f["id"]: f.get("flag") for f in json.loads((repo / "harness/faults.json").read_text(encoding="utf8"))["faults"]}
    out = []
    for p in sorted((bench / "known/runs").glob("*.json")):
        inc = json.loads(p.read_text(encoding="utf8"))
        truth = inc["groundTruth"]
        if truth["faultId"].upper().startswith("H"):
            raise EvidenceError("A held-out run was found. This scorer is for known faults only; nothing was scored.")
        if f"runs/{p.name}" not in listed or f"proof/{p.name}" not in listed:
            raise EvidenceError(f"{p.name} is not in the checksum list; nothing was scored.")
        v = validity[p.stem]
        out.append({"case": p.stem, "inc": inc, "truth": truth["rootCauseService"], "validity": v, "group": GROUPS[v["status"], v["group"]],
                    "flag": flags.get(truth["faultId"]), "proof": json.loads((bench / "known/proof" / p.name).read_text(encoding="utf8"))})
    return out


def live_input(incident: dict, case: str = "incident") -> dict:
    """What the engine gets in the app: observations as they come back from its database, which has no column for the numeric baseline.
    The normal value also stands in the text of each metric, so Gemini's request is the same either way; only the offline rules read the number."""
    out = engine_input(incident, case)
    for i in out["telemetry"]:
        i.pop("baseline", None)
    return out


def leak_signs(cases: list[dict]) -> dict[str, re.Pattern]:
    """Texts that only the answer side contains. A service name is not one of them: the faulty service is normally part of the telemetry."""
    signs = {name: name for name in ANSWER_FIELDS}
    for n, c in enumerate(cases, 1):
        inc, truth = c["inc"], c["inc"]["groundTruth"]
        for what, text in (("run id", inc["id"]), ("run name", c["case"]), ("title", inc.get("title")), ("note", inc.get("note")), ("fault id", truth["faultId"]),
                           ("fault flag", c["flag"]), ("validity note", c["validity"]["why"]), ("fault type", f'"{truth["type"]}"')):  # a type can be a plain word ("network"), so only as a data value
            if text and text != '""':
                signs[f"{what} {n}"] = text
    return {k: re.compile("|".join(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])" for t in {s.lower(), json.dumps(s)[1:-1].lower()})) for k, s in signs.items()}


# ---------- limits ----------
def checked_limits(given: dict | None) -> dict:
    out = {**LIMITS, **{k: v for k, v in (given or {}).items() if v is not None}}
    for k, v in out.items():
        if k not in LIMITS or not 0 < v <= LIMITS[k]:
            raise ValueError(f"The limit for {k} can be lowered but not raised above {LIMITS.get(k)}.")
    return out


def cost_units(tokens: dict) -> int | None:
    """The price of an answered request, or None when Google's numbers do not settle it. Thinking tokens that are not reported are never taken as
    zero: Google's total shows them (total = input + output + thinking), and without a total the price is unknown."""
    i, o, t, total = (tokens.get(k) for k in ("input", "output", "thinking", "total"))
    if i is None:
        return None
    if total is not None:
        if total < i + (o or 0) + (t or 0):
            return None  # contradictory
        return i * IN_UNITS + (total - i) * OUT_UNITS
    if o is None or t is None:
        return None
    return i * IN_UNITS + (o + t) * OUT_UNITS


class Meter:
    """The one place every request passes, first attempts and retries alike. It sits in the HTTP client, below the retry loop of gemini.py.

    Before a request is sent, its highest possible price is reserved. The reservation is replaced by the real price when Google reports it and is
    returned when Google answers with an error (4xx and 5xx are not billed). After a timeout, or without token numbers, it stays spent."""

    def __init__(self, client: httpx.Client, limits: dict, signs: dict[str, re.Pattern], *, tier: str | None = None, clock=time.monotonic, sleep=time.sleep):
        self.tier = tier
        self.client, self.limits, self.signs, self.clock, self.sleep = client, limits, signs, clock, sleep
        self.sent = self.units = self.reserved = self.failures = self.unknown_cost = 0
        self.paced = 0.0
        self.started, self.last = clock(), None
        self.tokens: Counter = Counter()
        self.statuses: Counter = Counter()
        self.identity = IdentityGuard(APPROVED_MODEL)
        client.event_hooks = {"request": [*client.event_hooks["request"], self.before], "response": [*client.event_hooks["response"], self.after]}

    def check_time(self) -> None:
        if self.clock() - self.started >= self.limits["minutes"] * 60:
            raise Stop(f"Benchmark stopped: the time limit of {self.limits['minutes']} minutes is reached.")

    def before(self, request: httpx.Request) -> None:
        self.check_time()
        if request.method == "GET":
            return  # the model look-up of the preflight: free, and it carries no incident
        body = json.loads(request.content)
        text = "\n".join(p.get("text", "") for c in body["contents"] for p in c["parts"]).lower()
        for name, sign in self.signs.items():
            if sign.search(text):
                raise Stop(f"Benchmark stopped: a request contained a sign of the correct answer ({name}). It was not sent.")
        if self.sent >= self.limits["requests"]:
            raise Stop(f"Benchmark stopped: the next request would exceed the limit of {self.limits['requests']} requests. It was not sent.")
        worst = len(request.content) * IN_UNITS + MAX_OUTPUT_TOKENS * OUT_UNITS  # a token is at least one byte
        if self.units + worst > round(self.limits["usd"] * UNITS):
            raise Stop(f"Benchmark stopped: the next request could exceed the limit of ${self.limits['usd']:.2f}. It was not sent.")
        self.sent += 1
        self.units += worst
        self.reserved = worst
        self.last = self.clock()

    def after(self, response: httpx.Response) -> None:
        if response.request.method == "GET":
            return
        if 400 <= response.status_code < 600:
            self.statuses[response.status_code] += 1
            self.units -= self.reserved
            return
        response.read()  # a connection that breaks here is retried by gemini.py, and the reservation stays
        self.statuses[response.status_code] += 1
        try:
            data = response.json()
        except ValueError:
            data = None
        record = from_rest(APPROVED_MODEL, response.status_code, 0, data, response.headers)
        price = cost_units(record["tokens"])
        if price is None:
            self.unknown_cost += 1  # the reservation stays
        else:
            self.units += price - self.reserved
            self.tokens.update({"input": record["tokens"]["input"], "outputWithThinking": (price - record["tokens"]["input"] * IN_UNITS) // OUT_UNITS})
        self.identity(record)
        if self.units > round(self.limits["usd"] * UNITS):
            raise Stop(f"Benchmark stopped: the limit of ${self.limits['usd']:.2f} is passed.")
        self.check_time()

    def ask(self, prompt: str, key: str, model: str):
        """call_gemini with a pause before it, and an end after several failures in a row. The retries inside call_gemini use the same client."""
        if self.last is not None and (wait := self.last + GAP_S - self.clock()) > 0:
            self.sleep(wait)
            self.paced += wait
        try:
            reply = call_gemini(prompt, key, model, client=self.client, sleep=self.sleep)
        except ModelIdentityError:
            raise
        except Exception as e:
            self.failures += 1
            if self.failures >= FAILURES_IN_A_ROW:
                raise Stop(f"Benchmark stopped: {self.failures} requests failed in a row, retries included. The last error: {e}") from e
            raise
        self.failures = 0
        return reply

    def report(self) -> dict:
        errors = {str(k): v for k, v in sorted(self.statuses.items()) if k != 200}
        return {"tier": TIERS.get(self.tier), "limits": self.limits, "requestsSent": self.sent, "answered": self.statuses[200], "errors": errors, "noAnswer": self.sent - sum(self.statuses.values()),
                "usd": self.units / UNITS, "usdIsUpperBound": bool(self.unknown_cost or self.sent != sum(self.statuses.values())), "answersWithoutTokenCounts": self.unknown_cost,
                "tokens": dict(self.tokens), "minutes": round((self.clock() - self.started) / 60, 2)}


# ---------- scoring ----------
def affected(proof: dict) -> list[str]:
    """Services that independent Prometheus proof shows changed: errors appeared or handling time at least doubled (+20 ms)."""
    c, d, out = proof["control"], proof["during"], set()
    out |= {s for s, v in d["errors_per_min"].items() if v > c["errors_per_min"].get(s, 0) * 2 + 0.3}
    out |= {op.split(" | ")[0] for op, v in d["op_mean_ms"].items() if c["op_mean_ms"].get(op) is not None and v > 2 * c["op_mean_ms"][op] + 20}
    return sorted(out)


def miss_reason(services: list[str], c: dict) -> str:
    known = {norm_service(i["service"]) for i in c["inc"]["telemetry"]}
    if norm_service(c["truth"]) not in known:
        return "cause not in the data"
    if not services:
        return "no diagnosis"
    return "symptom chosen instead of the cause" if norm_service(services[0]) in {norm_service(s) for s in affected(c["proof"])} else "cause in the data but not selected"


def line(services: list[str], c: dict, *, failure: str | None = None, reason: str | None = None, result: dict | None = None, source: str) -> dict:
    """One answer of one source. Inconclusive runs get no rank at all, so nothing later can count them as correct or incorrect."""
    out = {"source": source, "answers": services, "failure": failure}
    if result:
        cv = citation_validity([result["hypotheses"]])
        out |= {"confidence": [h["confidence"] for h in result["hypotheses"]], "check7": [h["check"]["verdict"] for h in result["hypotheses"]], "evidenceRefs": cv["refs"], "evidenceValid": cv["verified"]}
    if c["group"] in ("headline", "extra"):
        rank = None if failure else rank_of(services, c["truth"])
        accepted = [] if failure else [r for t in (c["truth"], *c["validity"].get("alsoAcceptable", [])) if (r := rank_of(services, t))]
        out |= {"rank": rank, "rankAcceptable": min(accepted, default=None), "missReason": None if rank else reason or miss_reason(services, c)}
    return out


def top3(result: dict) -> list[str]:
    return list(dict.fromkeys(h["service"] for h in result["hypotheses"]))[:3]


def failed_how(calls: list[dict]) -> str:
    return "unusable answer" if calls and calls[-1]["httpStatus"] == 200 else "Gemini request failed"


def score_case(n: int, c: dict, *, meter: Meter | None = None, guard: IdentityGuard | None = None) -> dict:
    """One row, with the correct answer. meter and guard: a model run; without them only the offline rules answer."""
    cid = f"case-{n:02d}"
    live = live_input(c["inc"], cid)
    rules = investigate(live, allow_gemini=False)
    other = investigate(engine_input(c["inc"], cid), allow_gemini=False)
    flagged = {x["service"] for x in rules["serviceMap"]["nodes"] if x["status"] == "trouble"}
    row = {"id": cid, "group": c["group"], "servicesInData": len(rules["serviceMap"]["nodes"]), "geminiCalls": [],
           "offlineLive": line(top3(rules), c, result=rules, source="offline rules"), "offlineNotLive": line(top3(other), c, result=other, source="offline rules"),
           "restricted": {"case": c["case"], "why": c["validity"]["why"], "flagged": sorted(flagged), "affectedByProof": affected(c["proof"]), "hypotheses": rules["hypotheses"]}}
    if c["group"] in ("headline", "extra"):
        row["restricted"] |= {"truth": c["truth"], "alsoAcceptable": c["validity"].get("alsoAcceptable", []), "flaggedNotAffected": sorted(flagged - set(affected(c["proof"])) - {c["truth"]})}
    if not meter:
        return row
    paced = meter.paced
    r = investigate(live, gemini=meter.ask, on_call=guard)
    calls = list(r["context"].get("geminiCalls") or [])
    failure = answer_failure(r, guard.expected)
    reason = failed_how(calls) if failure else None
    row |= {"gemini": line([] if failure else top3(r), c, failure=failure, reason=reason, result=None if failure else r, source="gemini"),
            "combined": line(top3(r), c, result=r, source="offline rules" if failure else "gemini"),  # what a user sees: the answer of whoever gave it
            "latencyMs": r["latencyMs"] - round((meter.paced - paced) * 1000), "reconsidered": bool(r.get("reconsidered")), "geminiCalls": calls}
    row["restricted"]["hypotheses"] = r["hypotheses"]
    try:
        b = baseline_raw(live, config.gemini_key(), config.gemini_model(), gemini=meter.ask, on_call=guard)
        require_verified(b["geminiCalls"], guard.expected)
        row["simplePrompt"] = line(b["services"], c, source="gemini")
        row["geminiCalls"] += b["geminiCalls"]
    except ModelIdentityError:
        raise
    except Exception as e:  # noqa: BLE001  counts as a miss, never silently dropped
        row["geminiCalls"] += getattr(e, "calls", [])
        row["simplePrompt"] = line([], c, failure=str(e), reason=failed_how(getattr(e, "calls", [])), source="gemini")
    return row


def cross_check(rows: list[dict], meter: Meter, preflight_requests: int) -> None:
    """Independent of how a row was made: every answer credited to Gemini needs its own verified response, and every request must be accounted for."""
    def stop(row: dict, why: str):
        raise Stop(f"Benchmark stopped: {why} (pass {row['pass']}, {row['id']}). An offline answer must never count as a Gemini answer.")

    for row in rows:
        verified = {c["purpose"] for c in row["geminiCalls"] if c["httpStatus"] == 200 and c["servedModel"] == APPROVED_MODEL}
        for name, purpose in (("gemini", "first-answer"), ("simplePrompt", "raw-baseline")):
            x = row[name]
            if x["source"] != "gemini":
                stop(row, f"an answer of the {x['source']} stands in the Gemini results")
            if x["failure"] and (x["answers"] or x.get("rank") or x.get("rankAcceptable")):
                stop(row, "a failed request has an answer")
            if not x["failure"] and purpose not in verified:
                stop(row, "a counted Gemini answer has no verified response")
        both = row["combined"]
        if (both["source"] == "gemini") == bool(row["gemini"]["failure"]) or both["answers"] != (row["offlineLive"] if row["gemini"]["failure"] else row["gemini"])["answers"]:
            stop(row, "the combined answer does not come from the source it names")
    recorded = sum(len(r["geminiCalls"]) for r in rows) + preflight_requests
    if recorded != meter.sent:
        raise Stop(f"Benchmark stopped: {meter.sent} requests were sent but {recorded} are recorded.")


# ---------- report ----------
def accuracy(rows: list[dict], name: str) -> dict:
    xs = [r[name] for r in rows]
    out = {"scenarios": len(xs), "top1": sum(x["rank"] == 1 for x in xs), "top3": sum(bool(x["rank"]) for x in xs), "top1AlsoAcceptable": sum(x["rankAcceptable"] == 1 for x in xs),
           "top3AlsoAcceptable": sum(bool(x["rankAcceptable"]) for x in xs), "misses": dict(Counter(x["missReason"] for x in xs if x["missReason"]))}
    if name != "simplePrompt":  # it cites nothing
        out |= {"evidenceValid": sum(x.get("evidenceValid", 0) for x in xs), "evidenceRefs": sum(x.get("evidenceRefs", 0) for x in xs)}
    if name in ("gemini", "simplePrompt"):
        out["failures"] = sum(bool(x["failure"]) for x in xs)
    if name == "combined":
        out |= {"answersFromGemini": sum(x["source"] == "gemini" for x in xs), "answersFromOfflineRules": sum(x["source"] != "gemini" for x in xs)}
    return out


def confidence(rows: list[dict], name: str) -> dict:
    return {**Counter((r[name].get("confidence") or ["failed" if r[name]["failure"] else "no diagnosis"])[0] for r in rows)}


def group_report(rows: list[dict], group: str, passes: int, gemini: bool) -> dict:
    mine = [r for r in rows if r["group"] == group]
    each = [[r for r in mine if r["pass"] == p] for p in range(1, passes + 1)]
    scored = group != "inconclusive"
    figures = accuracy if scored else confidence
    out: dict = {"scenarios": len(each[0]), "repeats": passes}
    if not scored:
        out["meaning"] = "Confidence of the first answer. The effect of these faults is not in the data, so no answer is called correct or incorrect."
    # The offline rules give the same answer every time, so they are shown once.
    out |= {"offlineRulesLiveBehaviour": figures(each[0], "offlineLive"), "offlineRulesNotLiveBehaviour": figures(each[0], "offlineNotLive")}
    if scored:
        flagged = sum(len(r["restricted"]["flagged"]) for r in each[0])
        wrong = sum(len(r["restricted"]["flaggedNotAffected"]) for r in each[0])
        out["falsePositiveServices"] = {"flagged": flagged, "notAffectedByProof": wrong, "rate": round(wrong / flagged, 3) if flagged else None}
    if gemini:
        out["passes"] = [{"pass": p, "gemini": figures(rs, "gemini"), "combinedSystem": figures(rs, "combined"), **({"simplePrompt": figures(rs, "simplePrompt")} if scored else {})} for p, rs in enumerate(each, 1)]
        if scored:
            out["averageOfRepeats"] = {n: {k: round(statistics.mean(x[n][k] for x in out["passes"]), 2) for k in ("top1", "top3")} for n in ("gemini", "combinedSystem", "simplePrompt")}
            out["sameGeminiRankInEveryPass"] = sum(len({r["gemini"]["rank"] for r in same}) == 1 for same in zip(*each))
    return out


def public_row(r: dict) -> dict:
    return {k: {f: r[k][f] for f in PUBLIC_LINE if f in r[k]} if isinstance(r[k], dict) else r[k] for k in PUBLIC if k in r}


def run(bench: Path, *, gemini: bool = False, tier: str | None = None, limits: dict | None = None, client: httpx.Client | None = None, repo: Path | None = None,
        answers: list | None = None, clock=time.monotonic, sleep=time.sleep) -> dict:
    """The result holds no correct answers; `answers` collects the full rows separately, after a complete run only.
    Raises ModelIdentityError or EvidenceError instead of scoring; the exception then carries the used budget as `budget`."""
    repo, limits = repo or REPO, checked_limits(limits)
    if gemini and tier not in TIERS:
        raise Stop("Nothing was sent: the owner of the Gemini project has not confirmed whether it is on the free or the paid tier.")
    if gemini and os.environ.get("AEGIS_AGENT"):
        raise Stop("Nothing was sent: AEGIS_AGENT is set. The agent path sends its own requests, which the limits of this scorer would not see.")
    passes, rows, checks, meter = PASSES if gemini else 1, [], [], None
    own = gemini and client is None
    http = client or (httpx.Client(timeout=60) if gemini else None)
    try:
        guard, preflight_requests = IdentityGuard(APPROVED_MODEL), 0
        for p in range(1, passes + 1):
            cases = load_cases(bench, repo)
            sent = [c for c in cases if c["group"] != "excluded"]
            if gemini:
                meter = meter or Meter(http, limits, leak_signs(cases), tier=tier, clock=clock, sleep=sleep)
                before = meter.sent
                checks.append(require_preflight(config.gemini_key(), config.gemini_model(), client=http))
                preflight_requests += meter.sent - before
            new = [{"pass": p, **score_case(n, c, meter=meter, guard=guard)} for n, c in enumerate(sent, 1)]
            rows += new
            check_evidence(bench, repo)
            if gemini:
                cross_check(rows, meter, preflight_requests)
        groups = Counter(c["group"] for c in cases)
        res = {
            "at": datetime.now(timezone.utc).isoformat(), "benchmark": "A: known faults", "status": "COMPLETE", "gemini": gemini, "model": config.gemini_model() if gemini else None,
            "scenarios": f"{groups['headline']} scenarios" + (f", each repeated {passes} times. Repeats show stability; they are not further scenarios." if gemini else ""),
            "runs": {g: groups[g] for g in ("headline", "extra", "inconclusive", "excluded")},
            "headline": group_report(rows, "headline", passes, gemini), "extra": group_report(rows, "extra", passes, gemini), "inconclusive": group_report(rows, "inconclusive", passes, gemini),
            "limits": ["Too few scenarios for a reliable accuracy figure.", "There are no recordings without a fault, so false alarms on a healthy system are not measured.",
                       "Some normal values were recorded while an earlier fault still had an effect."],
            "modelIdentity": {**summarize_identity(guard.records), "expected": guard.expected, "preflights": checks} if gemini else None,
            "budget": meter.report() if gemini else None,
            "rows": [public_row(r) for r in rows],
        }
        if answers is not None:
            answers.extend(rows)
        return res
    except BaseException as e:
        e.budget = meter.report() if meter else None
        raise
    finally:
        if own:
            http.close()


def incomplete(e: BaseException) -> dict:
    """What is kept of a run that did not finish: the reason and the budget, never a figure, also not of finished passes."""
    stopped = e
    if not isinstance(e, ModelIdentityError):
        last = traceback.extract_tb(e.__traceback__)[-1]
        stopped = ModelIdentityError(str(e) if isinstance(e, EvidenceError) else f"Unexpected {type(e).__name__} at {Path(last.filename).name}:{last.lineno}")
    return {**stopped_report(stopped), "benchmark": "A: known faults", "accuracy": "none: the run did not finish", "budget": getattr(e, "budget", None)}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bench", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--gemini", action="store_true", help=f"real Gemini requests, {PASSES} passes")
    plan = ap.add_mutually_exclusive_group()
    for t in TIERS:
        plan.add_argument(f"--{t}-tier-confirmed-by-owner", dest="tier", action="store_const", const=t, help=f"the owner has seen Plan = {t.capitalize()} for the project of this key")
    for k, kind in (("requests", int), ("usd", float), ("minutes", float)):
        ap.add_argument(f"--max-{k}", type=kind, help=f"lower the limit of {LIMITS[k]}")
    ap.add_argument("--answer-report", metavar="FILE", help="write the full rows with the correct answers to FILE, outside the repository")
    a = ap.parse_args(argv)
    if a.out.exists():
        sys.exit(f"{a.out} exists already; earlier results are never overwritten.")
    try:
        limits = checked_limits({"requests": a.max_requests, "usd": a.max_usd, "minutes": a.max_minutes})
    except ValueError as e:
        sys.exit(str(e))
    if a.answer_report:
        write_answer_report(a.answer_report, [])  # refuse a wrong place before anything runs
    answers: list[dict] = []
    try:
        res = run(a.bench, gemini=a.gemini, tier=a.tier, limits=limits, answers=answers)
    except (Exception, KeyboardInterrupt) as e:
        out = incomplete(e)
        a.out.write_text(json.dumps(out, indent=1), encoding="utf8")
        print(f"INCOMPLETE: {out['reason']}")
        sys.exit(2)
    if a.answer_report:
        write_answer_report(a.answer_report, answers)
    a.out.write_text(json.dumps(res, indent=1), encoding="utf8")
    print(json.dumps({k: res[k] for k in ("scenarios", "headline", "extra", "inconclusive", "budget")}, indent=1))


if __name__ == "__main__":
    main()
