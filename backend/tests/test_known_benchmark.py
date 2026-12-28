"""The scorer of Benchmark A on an invented folder. Every Gemini answer is a local fake: no network, and none of the real runs is scored."""
import hashlib
import json

import httpx
import pytest
from test_isolation import CANARY, MARKED, free_of_answers
from test_model_identity import DOUBTFUL, GOOD, KEY, Fake, body, conn, env  # noqa: F401  shared fakes and fixtures

from app import config, known_benchmark as kb, model_identity as mi, repo as db_repo
from app.baseline import baseline_raw
from app.gemini import GeminiReply
from app.investigate import investigate
from app.isolation import engine_input

M = mi.APPROVED_MODEL
OK, SIMPLE = body(["ok"]), body(["pay"])
CASES = {"Z1": ("valid", "core"), "Z2": ("valid", "core"), "Z3": ("valid", "extra"), "Z4": ("inconclusive", "core"), "Z5": ("invalid", "core")}
PER_PASS = 1 + 4 * 2  # preflight, then AEGIS and the simple prompt for the four runs that are sent
FIGURES = ("top1", "top3", "rank", "headline", "passes", "missReason", "rows", "falsePositive", "confidence")


def sums(folder, names):
    return "".join(f"{hashlib.sha256((folder / n).read_bytes()).hexdigest()}  {n}\n" for n in names)


class Clock:
    """Time passes only when something sleeps, or when a test moves it."""

    def __init__(self):
        self.now, self.slept = 0.0, []

    def __call__(self):
        return self.now

    def sleep(self, s):
        self.slept.append(s)
        self.now += s


def seal(b, r, monkeypatch):
    names = [f"{d}/{p.name}" for d in ("runs", "proof") for p in sorted((b / "known" / d).glob("*.json"))]
    (b / "known.sha256").write_text(sums(b / "known", names))
    (r / "docs/benchmarks/known-runs.sha256").write_text("# list\n" + sums(b / "known", names))
    (b / "validity.sha256").write_text(sums(b, ["validity.json"]) + "2026-12-25T12:23:28Z\n")
    (r / "docs/benchmarks/original-runs.sha256").write_text(sums(r, ["harness/faults.json"]))
    monkeypatch.setattr(kb, "VALIDITY_SHA256", hashlib.sha256((b / "validity.json").read_bytes()).hexdigest())


@pytest.fixture()
def bench(tmp_path, monkeypatch):
    b, r = tmp_path / "bench", tmp_path / "repo"
    for d in (b / "known/runs", b / "known/proof", r / "harness", r / "docs/benchmarks"):
        d.mkdir(parents=True)
    truths = {"Z1": "pay", "Z2": "cart", "Z3": "pay", "Z4": "pay", "Z5": "pay"}
    proof = {"control": {"errors_per_min": {}, "op_mean_ms": {}}, "during": {"errors_per_min": {"pay": 3}, "op_mean_ms": {}}}
    for z, truth in truths.items():
        metric = {"id": "m2", "kind": "metric", "service": "cart", "ts": "10:00:00", "text": "p95_latency_ms (normal: 5)", "value": 90, "baseline": 5}
        inc = {**MARKED, "id": f"run-{z.lower()}-{CANARY}", "telemetry": [*MARKED["telemetry"], metric], "groundTruth": {"faultId": z, "type": "network", "rootCauseService": truth}}
        (b / f"known/runs/{z}.json").write_text(json.dumps(inc)), (b / f"known/proof/{z}.json").write_text(json.dumps(proof))
    (b / "validity.json").write_text(json.dumps({"new": {z: {"status": s, "group": g, "why": f"why {z} {CANARY}"} for z, (s, g) in CASES.items()}}))
    (r / "harness/faults.json").write_text(json.dumps({"faults": [{"id": z, "flag": f"flag{z}Failure"} for z in CASES]}))
    seal(b, r, monkeypatch)
    return b, r


def start(bench, fake, **kw):
    clock = kw.pop("clock", None) or Clock()
    return kb.run(bench[0], repo=bench[1], **{"gemini": True, "tier": "free", "client": fake.client, "clock": clock, "sleep": clock.sleep, **kw})


def stopped(bench, fake, match, error=mi.ModelIdentityError, **kw):
    """The run must stop, and what is kept of it must hold no figure and no correct answer."""
    answers = []
    with pytest.raises(error, match=match) as e:
        start(bench, fake, answers=answers, **kw)
    out = kb.incomplete(e.value)
    assert out["status"] == "INCOMPLETE" and answers == []
    text = json.dumps({k: v for k, v in out.items() if k != "reason"})
    assert not [f for f in FIGURES if f'"{f}' in text]
    free_of_answers(out)
    return out


class Script(Fake):
    """Answers by the kind of request, so that a test can disturb one kind or one position. `at` maps a request number (from 1) to an answer."""

    def __init__(self, first=None, second=None, simple=None, at=None, every=None):
        super().__init__(OK)
        self.kinds, self.at, self.every = {"first": first or body(), "second": second or body(), "simple": simple or SIMPLE, "preflight": OK}, at or {}, every

    @staticmethod
    def kind(req):
        p = json.loads(req.content)["contents"][0]["parts"][0]["text"]
        return "preflight" if p.startswith("Return this JSON") else "simple" if p.startswith("Here are the alerts") else "second" if "A check objects" in p else "first"

    def handle(self, req):
        if req.method == "POST":
            n = len(self.posts) + 1
            self.answers = [self.at.get(n, self.every if self.every is not None else self.kinds[self.kind(req)])]
        return super().handle(req)


# ---------- a complete run and its report ----------
def test_complete_run_counts_groups_passes_and_sources_separately(bench):
    answers, f = [], Script()
    res = start(bench, f, answers=answers)
    assert res["status"] == "COMPLETE" and len(f.posts) == 3 * PER_PASS and len(f.gets) == 3 and res["budget"]["requestsSent"] == 27
    assert res["runs"] == {"headline": 2, "extra": 1, "inconclusive": 1, "excluded": 1}
    assert res["scenarios"].startswith("2 scenarios, each repeated 3 times")
    head = res["headline"]
    assert head["scenarios"] == 2 and [p["pass"] for p in head["passes"]] == [1, 2, 3]  # three passes over 2 scenarios, never 6
    for p in head["passes"]:
        assert {p[k]["scenarios"] for k in ("gemini", "combinedSystem", "simplePrompt")} == {2}
        assert p["gemini"]["top1"] == 1 and p["gemini"]["failures"] == 0 and p["gemini"]["misses"] == {"symptom chosen instead of the cause": 1}
        assert p["combinedSystem"]["answersFromGemini"] == 2 and p["combinedSystem"]["answersFromOfflineRules"] == 0
    assert head["averageOfRepeats"]["gemini"] == {"top1": 1, "top3": 1} and head["sameGeminiRankInEveryPass"] == 2
    assert head["offlineRulesLiveBehaviour"]["scenarios"] == 2 and "passes" not in head["offlineRulesLiveBehaviour"]
    assert res["extra"]["scenarios"] == 1 and res["extra"]["passes"][0]["gemini"]["top1"] == 1
    assert res["modelIdentity"]["status"] == "match" and len(res["modelIdentity"]["preflights"]) == 3
    free_of_answers(res, *[q.content.decode() for q in f.posts])
    assert KEY not in json.dumps([res, answers])
    assert len(answers) == 12 and answers[0]["restricted"]["truth"] == "pay" and "answers" not in json.dumps(res["rows"])


def test_inconclusive_runs_are_never_correct_or_incorrect_and_invalid_runs_are_not_sent(bench):
    answers = []
    res = start(bench, Script(), answers=answers)
    text = json.dumps(res["inconclusive"])
    assert not any(w in text for w in ("top1", "top3", "misses", "falsePositive")) and res["inconclusive"]["passes"][0]["gemini"] == {"high": 1}
    for r in [*res["rows"], *answers]:
        assert r["group"] != "excluded"
        if r["group"] == "inconclusive":
            assert "rank" not in json.dumps(r) and "missReason" not in json.dumps(r) and "truth" not in r.get("restricted", {})
    assert "Z5" not in {a["restricted"]["case"] for a in answers}


def test_failed_requests_are_misses_of_gemini_and_only_the_combined_system_gets_the_offline_answer(bench):
    f = Script(first=httpx.Response(403))
    res = start(bench, f)
    for p in res["headline"]["passes"]:
        assert p["gemini"]["top3"] == 0 and p["gemini"]["failures"] == 2 and p["gemini"]["misses"] == {"Gemini request failed": 2}
        assert p["combinedSystem"]["answersFromOfflineRules"] == 2 and p["combinedSystem"]["top3"] == res["headline"]["offlineRulesLiveBehaviour"]["top3"] > 0
        assert p["simplePrompt"]["failures"] == 0
    assert all(r["gemini"]["failure"] and r["gemini"]["rank"] is None for r in res["rows"] if r["group"] == "headline")


def test_unusable_answer_is_a_miss_with_its_own_reason(bench):
    res = start(bench, Script(first=body("no json"), simple=body("no json")))
    p = res["headline"]["passes"][0]
    assert p["gemini"]["misses"] == p["simplePrompt"]["misses"] == {"unusable answer": 2} and res["modelIdentity"]["status"] == "match"


def test_false_positive_services_are_judged_by_the_proof(bench):
    x = start(bench, Script())["headline"]["falsePositiveServices"]
    assert x["flagged"] >= 2 and 0 <= x["notAffectedByProof"] < x["flagged"]
    assert kb.affected({"control": {"errors_per_min": {}, "op_mean_ms": {"a | x": 10, "b | x": 10}}, "during": {"errors_per_min": {"c": 1}, "op_mean_ms": {"a | x": 41, "b | x": 39}}}) == ["a", "c"]


@pytest.mark.parametrize(("services", "truth", "reason"), [([], "pay", "no diagnosis"), (["pay"], "cart", "symptom chosen instead of the cause"),
                                                           (["cart"], "pay", "cause in the data but not selected"), (["pay"], "mail", "cause not in the data")])
def test_miss_reasons(bench, services, truth, reason):
    c = {**kb.load_cases(*bench)[0], "truth": truth}
    assert kb.miss_reason(services, c) == reason


def test_offline_run_sends_nothing(bench):
    f = Script()
    res = start(bench, f, gemini=False, tier=None)
    assert not f.posts and not f.gets and res["budget"] is None and "passes" not in res["headline"] and len(res["rows"]) == 4


# ---------- input parity ----------
def seen_by_gemini(inc):
    prompts = []

    def fake(prompt, key, model):
        prompts.append(prompt)
        return GeminiReply(json.dumps(DOUBTFUL), calls=[mi.from_rest(model, 200, 1)])

    investigate(inc, gemini=fake)
    baseline_raw(inc, KEY, M, gemini=fake)
    assert len(prompts) == 3  # first answer, second look, simple prompt
    return prompts


def offline(inc):
    r = investigate(inc, allow_gemini=False)
    return r["hypotheses"], r["serviceMap"], r["sop"]


def test_input_is_what_the_app_reads_back_from_its_database(conn, bench):  # noqa: F811
    real = kb.REPO / "data/incidents"
    assert db_repo.import_collected(conn, real) == 10 and db_repo.import_collected(conn, bench[0] / "known/runs") == 5
    for p in [*sorted(real.glob("run-*.json")), *sorted((bench[0] / "known/runs").glob("*.json"))]:
        inc = json.loads(p.read_text(encoding="utf8"))
        stored = db_repo.get_incident(conn, None, inc["id"])
        live = kb.live_input(inc)
        assert seen_by_gemini(stored) == seen_by_gemini(live) == seen_by_gemini(engine_input(inc)), p.name  # Gemini's request never depends on the number
        assert offline(stored) == offline(live), p.name
        named = [[h["service"] for h in offline(x)[0]] for x in (live, engine_input(inc))]
        assert named[0] == named[1], p.name  # the rules read the normal value from the text, so the number no longer changes who is named


def test_the_result_with_the_number_stays_in_its_own_line(bench, monkeypatch):
    real = kb.investigate

    def spy(inc, **kw):
        r = real(inc, **kw)
        if any("baseline" in i for i in inc["telemetry"]):
            assert kw["allow_gemini"] is False
            r["hypotheses"] = [{**h, "service": "only-with-number"} for h in r["hypotheses"]]
        return r

    monkeypatch.setattr(kb, "investigate", spy)
    answers = []
    start(bench, Script(first=httpx.Response(403)), answers=answers)
    for r in answers:
        assert r["offlineNotLive"]["answers"] == ["only-with-number"]
        assert "only-with-number" not in json.dumps([r[k] for k in ("gemini", "combined", "offlineLive", "simplePrompt")])


# ---------- evidence ----------
@pytest.mark.parametrize("post", [0, 1, PER_PASS, PER_PASS + 1, 3 * PER_PASS])  # before pass 1, during it, at its end, during pass 2, at the very end
@pytest.mark.parametrize("name", ["known/runs/Z1.json", "known/proof/Z5.json", "validity.json", "known.sha256"])
def test_evidence_changed_before_during_or_after_a_pass_stops_the_run(bench, post, name):
    p = bench[0] / name

    class Tamper(Script):
        def handle(self, req):
            res = super().handle(req)
            if len(self.posts) == post and req.method == "POST":
                p.write_text(p.read_text() + " \n0")
            return res

    f = Tamper()
    if post == 0:
        p.write_text(p.read_text() + " \n0")
    stopped(bench, f, "nothing was scored", error=kb.EvidenceError)
    assert len(f.posts) == -(-post // PER_PASS) * PER_PASS  # found at the end of the same pass, before the next one


def test_evidence_changed_together_with_its_own_list_is_refused(bench):
    b, r = bench
    (b / "known/runs/Z1.json").write_text((b / "known/runs/Z1.json").read_text() + " ")
    names = [f"{d}/{z}.json" for d in ("runs", "proof") for z in CASES]
    (b / "known.sha256").write_text(sums(b / "known", names))
    with pytest.raises(kb.EvidenceError, match="known-runs"):
        kb.load_cases(b, r)


def test_groups_changed_together_with_their_checksum_are_refused(bench):
    b, r = bench
    (b / "validity.json").write_text((b / "validity.json").read_text().replace("inconclusive", "valid"))
    (b / "validity.sha256").write_text(sums(b, ["validity.json"]))
    with pytest.raises(kb.EvidenceError, match="decided before scoring"):
        kb.load_cases(b, r)


def test_unlisted_and_heldout_runs_are_refused(bench):
    b, r = bench
    was = (b / "known/runs/Z1.json").read_text()
    (b / "known/runs/Z9.json").write_text(was)
    with pytest.raises(kb.EvidenceError, match="not in the checksum list"):
        kb.load_cases(b, r)
    (b / "known/runs/Z9.json").write_text(json.dumps({**MARKED, "groundTruth": {"faultId": "H01", "rootCauseService": CANARY}}))
    with pytest.raises(kb.EvidenceError, match="held-out") as e:
        kb.load_cases(b, r)
    free_of_answers(str(e.value))


def test_validity_pin_is_the_sealed_file():
    assert len(kb.VALIDITY_SHA256) == 64 and kb.PASSES == 3 and kb.LIMITS == {"requests": 123, "usd": 1.0, "minutes": 40}


# ---------- leak alarm ----------
@pytest.mark.parametrize(("sign", "what"), [("run-z2-zz-canary-answer", "run id"), (CANARY, "title"), ("Z3", "fault id"), ("flagZ1Failure", "fault flag"), ('"type": "network"', "fault type"),
                                            ("rootCauseService", "rootCauseService"), ("groundTruth", "groundTruth"), (f"Injected fault: {CANARY}", "note"), (f"why Z4 {CANARY}", "validity note")])
@pytest.mark.parametrize("kind", ["first", "simple"])
def test_a_sign_of_the_answer_in_a_request_stops_the_run_before_it_is_sent(bench, monkeypatch, sign, what, kind):
    name = "investigate" if kind == "first" else "baseline_raw"
    real = getattr(kb, name)

    def leaky(inc, *a, **kw):
        if kw.get("allow_gemini", True):
            inc = {**inc, "alerts": [*inc["alerts"], sign]}
        return real(inc, *a, **kw)

    monkeypatch.setattr(kb, name, leaky)
    f = Script()
    out = stopped(bench, f, "sign of the correct answer")
    assert [f.kind(q) for q in f.posts] == ["preflight"] + ["first"] * (kind == "simple") and out["budget"]["requestsSent"] == len(f.posts)
    signs = kb.leak_signs(kb.load_cases(*bench))
    assert [k for k, s in signs.items() if s.search(json.dumps([sign]).lower().replace('\\"', '"')) and k.startswith(what)]


def test_normal_words_are_not_signs(bench):
    signs = kb.leak_signs(kb.load_cases(*bench))
    text = "network latency, root causes, fault, pay, cart, abz1c, title, note"
    assert not [k for k, s in signs.items() if s.search(text)]


# ---------- fallback cross-check ----------
@pytest.mark.parametrize(("change", "match"), [
    (lambda r: r.update(gemini={**r["combined"]}), "stands in the Gemini results"),
    (lambda r: r.update(gemini={**r["combined"], "source": "gemini"}), "no verified response"),
    (lambda r: r["gemini"].update(answers=["pay"]), "failed request has an answer"),
    (lambda r: r["gemini"].update(rank=1), "failed request has an answer"),
    (lambda r: r["combined"].update(source="gemini"), "source it names"),
    (lambda r: r["simplePrompt"].update(source="offline rules"), "stands in the Gemini results"),
    (lambda r: r["geminiCalls"].pop(), "no verified response"),
    (lambda r: r["geminiCalls"][-1].update(servedModel="gemini-2.5-flash"), "no verified response"),
    (lambda r: r["geminiCalls"].append({**r["geminiCalls"][0]}), "are recorded"),
])
def test_an_offline_answer_marked_as_gemini_stops_the_run(bench, monkeypatch, change, match):
    real = kb.score_case

    def wrong(n, c, **kw):
        row = real(n, c, **kw)
        change(row) if n == 1 else None
        return row

    monkeypatch.setattr(kb, "score_case", wrong)
    f = Script(first=httpx.Response(403))
    stopped(bench, f, match)
    assert len(f.posts) == PER_PASS  # found at the end of the first pass


def test_agent_path_cannot_go_around_the_limits(bench, monkeypatch):
    monkeypatch.setenv("AEGIS_AGENT", "adk")
    f = Script()
    stopped(bench, f, "AEGIS_AGENT")
    assert not f.posts and not f.gets


# ---------- model identity ----------
@pytest.mark.parametrize("served", ["gemini-2.5-flash", None, "", 7, M + "-001"])
@pytest.mark.parametrize("kind", ["preflight", "first", "second", "simple"])
@pytest.mark.parametrize("in_pass", [1, 2, 3])
def test_wrong_missing_or_malformed_identity_stops_every_kind_of_request_in_every_pass(bench, served, kind, in_pass):
    class Late(Script):
        def handle(self, req):
            if req.method == "POST" and self.kind(req) == "preflight":
                self.passes = getattr(self, "passes", 0) + 1
            if req.method == "POST" and self.passes == in_pass and self.kind(req) == kind:
                self.every = {**self.kinds[kind], "modelVersion": served}
            return super().handle(req)

    f = Late(first=body(DOUBTFUL))
    out = stopped(bench, f, "served model")
    assert f.kind(f.posts[-1]) == kind and out["stoppedBy"]["servedModel"] != M and out["budget"]["requestsSent"] == len(f.posts)  # nothing after the first unverified answer


def test_identity_is_checked_on_the_answer_of_a_retry(bench):
    f = Script(at={2: httpx.Response(503), 3: {**body(), "modelVersion": "gemini-2.5-flash"}})
    stopped(bench, f, "served model was gemini-2.5-flash")
    assert len(f.posts) == 3


def test_the_meter_itself_refuses_an_unverified_answer(bench):
    for served in ("gemini-2.5-flash", None):
        f = Script(every={**body(), "modelVersion": served})
        meter = kb.Meter(f.client, kb.LIMITS, {})
        with pytest.raises(mi.ModelIdentityError):
            meter.ask("p", KEY, M)
        assert meter.sent == 1


def test_no_other_model_and_no_missing_key(bench, monkeypatch):
    f = Script()
    for model in ("gemini-2.5-flash", "gemini-3.5-flash"):
        monkeypatch.setenv("GEMINI_MODEL", model)
        stopped(bench, f, "not the approved model")
    monkeypatch.delenv("GEMINI_MODEL")
    assert config.gemini_model() == M  # without a setting, the approved model is asked
    monkeypatch.setenv("GEMINI_MODEL", M)
    monkeypatch.delenv("GEMINI_API_KEY")
    stopped(bench, f, "API key")
    assert not f.posts and not f.gets


@pytest.mark.parametrize("tier", [None, "", "Paid", "standard", True])
def test_the_tier_has_to_be_confirmed(bench, tier):
    f = Script()
    stopped(bench, f, "free or the paid tier", tier=tier)
    assert not f.posts and not f.gets


@pytest.mark.parametrize("tier", ["free", "paid"])
def test_the_report_names_the_tier_and_keeps_every_limit(bench, tier):
    b = start(bench, Script(), tier=tier)["budget"]
    kept = stopped(bench, Script(), "limit of 5 requests", tier=tier, limits={"requests": 5})["budget"]  # a stopped run has sent content too
    for x in (b, kept):
        assert x["tier"].startswith(f"{tier.capitalize()} Tier, stated by the owner, not verified") and ("Google may use the content" in x["tier"]) is (tier == "free")
    assert b["limits"] == {"requests": 123, "usd": 1.0, "minutes": 40} and b["usd"] > 0  # the money limit also holds on the free tier, in case the project is a paid one
    stopped(bench, Script(first=body(**usage()), simple=body(**usage())), r"limit of \$1.00", tier=tier)


# ---------- request limit ----------
def test_last_allowed_request_is_sent_and_the_next_one_is_not(bench):
    f = Script()
    assert start(bench, f, limits={"requests": 27})["status"] == "COMPLETE"
    f = Script()
    out = stopped(bench, f, "limit of 26 requests", limits={"requests": 26})
    assert len(f.posts) == 26 == out["budget"]["requestsSent"]


def test_every_retry_counts_and_cannot_pass_the_limit(bench):
    f = Script(at={2: httpx.Response(503), 3: httpx.Response(429)})
    out = stopped(bench, f, "limit of 3 requests", limits={"requests": 3})
    assert [f.kind(q) for q in f.posts] == ["preflight", "first", "first"] and out["budget"]["requestsSent"] == 3


def test_the_approved_limit_is_123_requests(bench):
    f = Script()
    meter = kb.Meter(f.client, kb.checked_limits(None), {})
    clock = Clock()
    meter.clock, meter.sleep, meter.started = clock, clock.sleep, 0.0
    with pytest.raises(kb.Stop, match="limit of 123 requests"):
        for _ in range(200):
            meter.ask("p", KEY, M)
    assert len(f.posts) == 123


@pytest.mark.parametrize("given", [{"requests": 124}, {"usd": 1.01}, {"minutes": 41}, {"requests": 0}, {"usd": -1}, {"usd": float("nan")}, {"minutes": float("inf")}, {"other": 1}])
def test_limits_can_only_be_lowered(bench, given):
    f = Script()
    with pytest.raises(ValueError, match="not raised"):
        start(bench, f, limits=given)
    assert not f.posts and not f.gets


# ---------- cost limit ----------
@pytest.mark.parametrize(("tokens", "units"), [
    ({"input": 100, "output": 20, "thinking": 30, "total": 150}, 300 + 50 * 25),
    ({"input": 100, "output": 20, "thinking": None, "total": 150}, 300 + 50 * 25),  # thinking not reported, but the total shows it
    ({"input": 12, "output": 8, "thinking": None, "total": 20}, 36 + 8 * 25),  # the total proves that there was none
    ({"input": 100, "output": None, "thinking": 30, "total": 130}, 300 + 30 * 25),
    ({"input": 100, "output": 20, "thinking": 30, "total": None}, 300 + 50 * 25),
    ({"input": 100, "output": 20, "thinking": 0, "total": 120}, 300 + 20 * 25),
    ({"input": 100, "output": 20, "thinking": None, "total": None}, None),  # never taken as zero
    ({"input": None, "output": 20, "thinking": 30, "total": 150}, None),
    ({"input": 100, "output": 20, "thinking": 30, "total": 120}, None),  # contradictory
    ({"input": None, "output": None, "thinking": None, "total": None}, None),
])
def test_price_of_an_answer(tokens, units):
    assert kb.cost_units(tokens) == units


def test_price_is_the_official_one():
    assert kb.cost_units({"input": 1_000_000, "output": 600_000, "thinking": 400_000, "total": 2_000_000}) / kb.UNITS == pytest.approx(0.30 + 2.50)


def test_spending_adds_thinking_tokens_as_output(bench):
    res = start(bench, Script())
    b = res["budget"]
    assert b["tokens"] == {"input": 2700, "outputWithThinking": 1350} and b["usd"] == pytest.approx(2700 * 0.30e-6 + 1350 * 2.50e-6) and b["usdIsUpperBound"] is False


def usage(**u):
    return {"usageMetadata": u} if u else {"usageMetadata": None}


def test_cost_limit_stops_before_a_request_that_could_pass_it(bench):
    expensive = body(**usage(promptTokenCount=1000, candidatesTokenCount=1000, thoughtsTokenCount=59_000, totalTokenCount=61_000))  # $0.1503, nearly all of it thinking
    f = Script(every=expensive)
    f.kinds["preflight"] = expensive
    meter = kb.Meter(f.client, kb.LIMITS, {}, sleep=lambda s: None)
    with pytest.raises(kb.Stop, match=r"could exceed the limit of \$1.00"):
        for _ in range(20):
            meter.ask("p", KEY, M)
    assert len(f.posts) == 6 and meter.units == 6 * 1_503_000 <= kb.UNITS  # a seventh could have reached $1.07
    stopped(bench, Script(first=expensive, simple=expensive), r"limit of \$1.00")


def test_a_lower_cost_limit_also_holds_for_a_retry(bench):
    f = Script(at={2: httpx.ReadTimeout("x")})
    out = stopped(bench, f, r"limit of \$0.30", limits={"usd": 0.30})
    assert len(f.posts) == 2  # the timed-out request may have been billed, so its retry does not fit any more
    assert out["budget"]["usdIsUpperBound"] is True and 0.16 < out["budget"]["usd"] <= 0.30


def test_missing_token_counts_reserve_the_highest_possible_price(bench):
    f = Script(first=body(**usage()), simple=body(**usage()))
    out = stopped(bench, f, r"limit of \$1.00")
    assert len(f.posts) == 1 + 6 and out["budget"]["answersWithoutTokenCounts"] == 6 and out["budget"]["usdIsUpperBound"] is True and out["budget"]["usd"] <= 1.0


def test_missing_thinking_tokens_without_a_total_are_not_zero(bench):
    f = Script(every=body(**usage(promptTokenCount=100, candidatesTokenCount=20)))
    meter = kb.Meter(f.client, kb.LIMITS, {}, sleep=lambda s: None)
    meter.ask("p", KEY, M)
    assert meter.unknown_cost == 1 and meter.units > kb.MAX_OUTPUT_TOKENS * kb.OUT_UNITS


def test_errors_give_the_reservation_back_and_timeouts_do_not():
    for answer, free in ((httpx.Response(429), True), (httpx.Response(500), True), (httpx.Response(403), True), (httpx.ReadTimeout("x"), False), (httpx.ConnectError("x"), False)):
        meter = kb.Meter(Script(every=answer).client, kb.LIMITS, {}, sleep=lambda s: None)
        with pytest.raises(Exception, match="Gemini request failed"):
            meter.ask("p", KEY, M)
        assert (meter.units == 0) is free


# ---------- time limit ----------
@pytest.mark.parametrize("at", [0, 4, 26])
def test_time_limit_stops_before_the_next_request(bench, at):
    clock = Clock()

    class Slow(Script):
        def handle(self, req):
            if req.method == "POST" and len(self.posts) == at:
                clock.now = 40 * 60 + 1
            return super().handle(req)

    f = Slow()
    stopped(bench, f, "time limit of 40 minutes", clock=clock)
    assert len(f.posts) == at + 1  # the request that was running; nothing after it, and no result from it


def test_time_limit_also_holds_for_a_retry_and_its_waiting_time(bench):
    clock = Clock()
    f = Script(at={2: httpx.Response(429, headers={"retry-after": "30"})})
    stopped(bench, f, "time limit of 0.2 minutes", limits={"minutes": 0.2}, clock=clock)
    assert len(f.posts) == 2 and clock.slept[-1] == 30


def test_requests_are_spaced_and_the_pause_is_not_counted_as_latency(bench):
    clock = Clock()
    res = start(bench, Script(), clock=clock)
    assert clock.slept == [5.0] * 24 and res["budget"]["minutes"] == 2.0  # 27 requests; the preflight of a pass follows at once
    # The pauses are simulated and the latency is real, so subtracting the pause of 5 s has to show.
    assert [round(r["latencyMs"] / 1000) for r in res["rows"]] == [-5] * 12


# ---------- errors ----------
@pytest.mark.parametrize("bad", [httpx.Response(429), httpx.Response(500), httpx.Response(503), httpx.ReadTimeout("x")])
def test_temporary_errors_are_retried_and_recorded(bench, bad):
    f = Script(at={2: bad})
    res = start(bench, f)
    assert len(f.posts) == 28 == res["budget"]["requestsSent"]
    status = getattr(bad, "status_code", 0)
    assert [c["httpStatus"] for c in res["rows"][0]["geminiCalls"]] == [status, 200, 200] and res["rows"][0]["gemini"]["failure"] is None
    assert res["budget"]["errors"] == ({str(status): 1} if status else {}) and res["budget"]["noAnswer"] == (0 if status else 1)


@pytest.mark.parametrize(("bad", "attempts"), [(httpx.Response(429), 4), (httpx.Response(500), 4), (httpx.Response(503), 4), (httpx.Response(403), 1)])
def test_three_failed_requests_in_a_row_stop_the_run(bench, bad, attempts):
    f = Script(first=bad, simple=bad)
    out = stopped(bench, f, "3 requests failed in a row")
    assert len(f.posts) == 1 + 3 * attempts == out["budget"]["requestsSent"] and out["budget"]["usd"] < 0.001


def test_repeated_timeouts_end_at_a_limit(bench):
    f = Script(first=httpx.ReadTimeout("x"), simple=httpx.ReadTimeout("x"))
    stopped(bench, f, r"limit of \$1.00")
    assert len(f.posts) == 1 + 6  # each may have been billed: six times the highest price of $0.164 fit into $1.00


def test_failed_second_look_keeps_the_first_answer(bench):
    res = start(bench, Script(first=body(DOUBTFUL), second=httpx.Response(403)))
    assert all(r["gemini"]["failure"] is None and [c["purpose"] for c in r["geminiCalls"]] == ["first-answer", "second-look", "raw-baseline"] for r in res["rows"])


def test_an_unexpected_error_leaves_the_budget_but_no_figures(bench, monkeypatch):
    monkeypatch.setattr(kb, "group_report", lambda *a: 1 / 0)
    f = Script()
    out = stopped(bench, f, "division", error=ZeroDivisionError)
    assert out["reason"].startswith("Unexpected ZeroDivisionError at ") and out["budget"]["requestsSent"] == 27


# ---------- command line ----------
@pytest.fixture()
def cli(bench, monkeypatch, tmp_path):
    monkeypatch.setattr(kb, "REPO", bench[1])
    made = []

    def go(fake, *args, out="o.json"):
        real = httpx.Client
        clock = Clock()
        monkeypatch.setattr(kb.httpx, "Client", lambda **kw: made.append(kw) or real(transport=httpx.MockTransport(fake.handle)))
        monkeypatch.setattr(kb.run, "__kwdefaults__", {**kb.run.__kwdefaults__, "clock": clock, "sleep": clock.sleep})
        kb.main(["--bench", str(bench[0]), "--out", str(tmp_path / out), *args])
        return json.loads((tmp_path / out).read_text())

    go.made = made
    return go


GO = ("--gemini", "--free-tier-confirmed-by-owner")


def test_command_line_complete_run(cli, capsys, tmp_path):
    key = tmp_path / "k.json"
    res = cli(Script(), *GO, "--answer-report", str(key))
    assert res["status"] == "COMPLETE" and cli.made == [{"timeout": 60}] and CANARY in key.read_text()
    free_of_answers(res, capsys.readouterr().out)
    with pytest.raises(SystemExit, match="never overwritten"):
        cli(Script())


@pytest.mark.parametrize("args", [("--gemini",), (*GO, "--max-requests", "5"), (*GO, "--max-usd", "0.1"), (*GO, "--max-minutes", "0.1")])
def test_command_line_stopped_run_shows_no_figures(cli, capsys, tmp_path, args):
    key = tmp_path / "k.json"
    with pytest.raises(SystemExit) as e:
        cli(Script(), *args, "--answer-report", str(key))
    printed, kept = capsys.readouterr().out, (tmp_path / "o.json").read_text()
    assert e.value.code == 2 and printed.startswith("INCOMPLETE") and json.loads(kept)["status"] == "INCOMPLETE" and json.loads(key.read_text())["rows"] == []
    assert not [x for x in FIGURES if f'"{x}' in kept or x in printed.split("INCOMPLETE")[1]]
    free_of_answers(printed, kept)


def test_command_line_accepts_either_tier(cli):
    for n, tier in enumerate(kb.TIERS):
        assert cli(Script(), "--gemini", f"--{tier}-tier-confirmed-by-owner", out=f"{n}.json")["budget"]["tier"] == kb.TIERS[tier]


def test_command_line_cannot_raise_a_limit_name_another_model_or_state_both_tiers(cli, tmp_path):
    for args in (("--max-requests", "124"), ("--max-usd", "2"), ("--max-minutes", "60"), ("--accept-served-model", "gemini-2.5-flash"), ("--paid-tier-confirmed-by-owner",)):  # the last one contradicts GO
        f = Script()
        with pytest.raises(SystemExit):
            cli(f, *GO, *args)
        assert not f.posts and not (tmp_path / "o.json").exists()
