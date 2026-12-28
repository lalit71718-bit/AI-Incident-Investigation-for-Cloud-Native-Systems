"""The software cycle around an incident: the pipeline tells AEGIS about a new version, an alert opens the incident, and a person can let AEGIS take the
version back. Real PostgreSQL, a real Git repository, the real agent over HTTP; only Docker is replaced."""
import json
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from telemetry_data import log, put
from test_remediation import MIN, SEC, ask, base, decide, dry, execute, investigated, log_of, recommended, shop  # noqa: F401
from test_telemetry import fresh, two  # noqa: F401
from test_tenancy import app  # noqa: F401

from app import ai_agent, alerts, detection, guard, webhook
from app.remediation import executor, recommend

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lab"))
import alert  # noqa: E402
import control  # noqa: E402
import pipeline  # noqa: E402

OLD, NEW, LATER = "a" * 40, "b" * 40, "c" * 40
DIFF = "--- a/payment.py\n+++ b/payment.py\n@@ -14,2 +14,3 @@\n-    return receipt(kind)\n+    bank = method.split(\":\")[1].upper()\n+    return receipt(kind, bank)"
HOOK = "/api/webhooks/alertmanager"


def released(a, at, version="1.1.0", commit=NEW, service="payment-service", **more):
    facts = {"event.name": "deployment", "service.version": version, "service.version.previous": "1.0.0", "vcs.ref.head.revision": commit, "vcs.ref.base.revision": OLD, "vcs.change.title": "Print the bank name on the receipt",
             "vcs.change.files": "payment.py", "vcs.change.diff": DIFF} | more
    put(a.url, a.org, a.conn["id"], [log(service, at, f"deployment: version {version} is live", "INFO", attributes={k: v for k, v in facts.items() if v is not None})], environment="lab")


@pytest.fixture()
def bad_release(shop, monkeypatch):  # noqa: F811
    """The trouble of the shop fixture began 20 seconds after a new version of payment-service."""
    a, b = shop
    released(a, a.start - 20 * SEC)
    a.live, a.taken = {"commit": NEW, "version": "1.1.0"}, []
    status = a.containers.status
    monkeypatch.setattr(a.containers, "status", lambda: [s | (a.live if s["service"] == "payment-service" else {}) for s in status()])

    def take_back(commit, who="aegis"):
        a.taken.append(commit)
        if a.live["commit"] != commit:
            raise pipeline.Stopped("Another version is live than the one that should be taken back.")
        a.live = {"commit": LATER, "version": "1.0.0"}
        return {"commit": LATER, "version": "1.0.0", "startedBefore": "2026-01-01T00:00:00Z", "startedAfter": datetime.now(timezone.utc).isoformat(), "branch": "aegis/take-back-bbbbbbb", "takenBack": commit}

    monkeypatch.setattr(pipeline, "take_back", take_back)
    return a, b


# ---------- the release in the evidence ----------

def shot(a, rid):
    return a.get(f"/api/incidents/{a.iid}/runs/{rid}").json()["snapshot"]["content"]


def test_a_release_is_saved_and_changes_nothing_in_the_result_of_the_rules(shop):  # noqa: F811
    a, _ = shop
    first = investigated(a, confirm=False)
    released(a, a.start - 20 * SEC)
    second = investigated(a, confirm=False)
    one, two_ = shot(a, first["investigationId"]), shot(a, second["investigationId"])
    assert one["releases"] == [] and len(two_["releases"]) == 1 and one["scoringSha256"] == two_["scoringSha256"]
    r = two_["releases"][0]
    assert (r["id"], r["service"], r["window"], r["version"], r["previousVersion"], r["commit"], r["diff"], r["takesBack"]) == ("V1", "payment-service", "lead", "1.1.0", "1.0.0", NEW, DIFF, False) and "V" in two_["formulas"]
    keep = lambda c: [(p["answer"], [(x["service"], x["failure"], x["confidence"]) for x in p["causes"]], [(x["service"], x["points"]) for x in p["candidates"]]) for p in c["result"]["analysis"]["problems"]]  # noqa: E731
    assert keep(one) == keep(two_)


def test_what_a_release_says_is_checked_shortened_and_without_secrets(shop):  # noqa: F811
    a, _ = shop
    released(a, a.start - 20 * SEC, commit="main; rm -rf /", **{"vcs.change.diff": "+ password=hunter22hunter\n" + "x" * 9000, "vcs.change.title": "a\nb" + "y" * 900})
    r = shot(a, investigated(a, confirm=False)["investigationId"])["releases"][0]
    assert r["commit"] is None and len(r["diff"]) <= 3000 and "hunter22" not in r["diff"] and "\n" not in r["title"] and len(r["title"]) <= 200
    back = recommended(a, "rollback-release")
    assert not back["executable"] and "names no commit" in back["whyNotExecutable"]


def test_another_company_never_sees_it(bad_release):
    a, b = bad_release
    investigated(a)
    assert b.get(base(a)).status_code == 404 and "Print the bank" not in b.get("/api/telemetry/records?kind=log").text


# ---------- which action fits ----------

def test_a_release_shortly_before_comes_first(bad_release):
    a, _ = bad_release
    investigated(a, confirm=False)
    back, restart = a.get(base(a)).json()["recommendations"]
    assert (back["action"]["id"], back["strength"], back["executable"], back["release"]["commit"], back["evidence"][0]) == ("rollback-release", "moderate", True, NEW, "V1")
    assert "the confidence in the cause is medium" in back["strengthReason"] and "at most strong" in back["strengthReason"]
    assert "24 seconds before its first failure" in back["why"] and "not a proof" in back["why"]
    assert (restart["action"]["id"], restart["strength"]) == ("restart-service", "weak") and "release" not in restart


@pytest.mark.parametrize("before,more,service", [(45 * MIN, {}, "payment-service"), (-3 * MIN, {}, "payment-service"), (20 * SEC, {"deployment.reason": "takes back 1234567"}, "payment-service"), (20 * SEC, {}, "api-gateway")])
def test_a_release_that_does_not_fit_is_not_blamed(shop, before, more, service):  # noqa: F811
    """Too long ago, only after the failures began, only undoing something, or of another service."""
    a, _ = shop
    if before > 25 * MIN:  # outside of everything that was read
        before = 25 * MIN
        a.sql("UPDATE telemetry_records SET ts=ts WHERE false")
    released(a, a.start - before, service=service, **more)
    if before == 25 * MIN:
        content = {"scope": {"windows": {"incident": {"start": a.start.isoformat()}}}, "releases": [{"service": service, "at": (a.start - 31 * MIN).isoformat(), "takesBack": False}]}
        assert recommend._release(content, service, []) is None
        return
    investigated(a, confirm=False)
    first, second = a.get(base(a)).json()["recommendations"]
    assert first["action"]["id"] == "restart-service" and first["strength"] == "moderate" and not second["executable"] and "release" not in second and "no message" in second["whyNotExecutable"]


@pytest.mark.parametrize("before,words", [(-10, "right before"), (3, "right before"), (45, "45 seconds before"), (400, "6 minutes before")])
def test_the_time_between_release_and_failure_in_words(before, words):
    """While a version is changed, the first requests already fail, so the first failure can be seen a moment before "live"."""
    start = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
    content = {"scope": {"windows": {"incident": {"start": start.isoformat()}}}, "releases": [{"service": "pay", "at": (start - before * SEC).isoformat(), "takesBack": False, "version": "2", "title": "x", "commit": NEW}]}
    assert words in recommend._by_release(recommend.RULES["errors"], recommend._release(content, "pay", []))[0][2]


def test_a_newer_version_after_the_failures_needs_a_person(bad_release):
    a, _ = bad_release
    released(a, a.start + 2 * MIN, version="1.1.1", commit=LATER)
    investigated(a, confirm=False)
    back = recommended(a, "rollback-release")
    assert back["release"]["commit"] == NEW and not back["executable"] and "another version" in back["whyNotExecutable"]


def test_an_investigation_from_before_this_version_still_has_recommendations(bad_release):
    a, _ = bad_release
    content = shot(a, investigated(a)["investigationId"])
    del content["releases"]
    assert [x["action"]["id"] for x in recommend.build(content)["recommendations"]] == ["restart-service", "rollback-release"]
    assert ai_agent.Evidence(content, []).changes == []


# ---------- approval, dry run, execution ----------

def test_the_change_goes_back_only_after_a_yes_and_a_dry_run(bad_release):
    a, _ = bad_release
    investigated(a)
    q = ask(a, "rollback-release")
    assert execute(a, a, q).status_code == 409 and a.taken == []
    q = decide(a, a, q).json()
    assert execute(a, a, q).json()["code"] == "dry_run_first" and a.taken == []
    d = dry(a, a, q).json()
    r = d["dryRuns"][-1]
    assert r["state"] == "passed" and a.taken == [] and f"take commit {NEW[:12]} back" in r["result"]["would"] and "test, build, deploy" in r["result"]["would"]
    assert next(c for c in r["result"]["conditions"] if c["id"] == "version")["ok"]
    done = execute(a, a, d).json()
    x = done["execution"]
    assert done["state"] == "completed" and x["state"] == "succeeded" and a.taken == [NEW] and a.containers.restarts == []
    assert x["result"]["answer"] | {"startedAfter": ""} == {"operation": "rollback", "service": "payment-service", "state": "running", "commit": LATER, "takenBack": NEW, "version": "1.0.0", "branch": "aegis/take-back-bbbbbbb", "startedBefore": "2026-01-01T00:00:00Z", "startedAfter": ""}
    said = next(d for name, d, _ in log_of(a) if name == "remediation_finished")
    assert f"commit {NEW[:12]} was taken back with the new commit {LATER[:12]}" in said and "not a recovery" in said
    text = a.get(f"{base(a)}/{q['id']}/report?format=md").text
    assert "Take the new version back" in text and "not checked" in text.lower()


def test_another_live_version_blocks(bad_release):
    a, _ = bad_release
    investigated(a)
    q = decide(a, a, ask(a, "rollback-release")).json()
    a.live = {"commit": LATER, "version": "1.2.0"}
    d = dry(a, a, q).json()["dryRuns"][-1]
    assert d["state"] == "blocked" and [c["id"] for c in d["result"]["conditions"] if not c["ok"]] == ["version"] and a.taken == []


def test_a_change_between_dry_run_and_execution_is_noticed(bad_release):
    a, _ = bad_release
    investigated(a)
    d = dry(a, a, decide(a, a, ask(a, "rollback-release")).json()).json()
    a.live = {"commit": LATER, "version": "1.2.0"}
    r = execute(a, a, d)
    assert r.status_code == 409 and "is running, not" in r.json()["error"] and a.taken == []


@pytest.mark.parametrize("answer", [{"takenBack": OLD}, {"commit": NEW}, {"commit": ""}, {"startedAfter": "2026-01-01T00:00:00Z"}])
def test_an_ok_of_the_agent_is_not_taken_on_trust(bad_release, monkeypatch, answer):
    a, _ = bad_release
    good = pipeline.take_back
    monkeypatch.setattr(pipeline, "take_back", lambda c: good(c) | answer)
    investigated(a)
    x = execute(a, a, dry(a, a, decide(a, a, ask(a, "rollback-release")).json()).json()).json()
    assert x["state"] == "failed" and x["execution"]["state"] == "failed"


def test_aegis_never_sends_a_commit_that_is_none():
    for commit in (None, "", "main", "b" * 39, "b" * 40 + ";", "-" + "b" * 39):
        with pytest.raises(executor.Failed):
            executor.Shop("http://127.0.0.1:1", "t" * 40).run("rollback", "payment-service", str(uuid.uuid4()), 1, commit)


# ---------- the agent ----------

@pytest.fixture()
def agent(monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "take_back", lambda c: calls.append(c) or {"commit": LATER, "takenBack": c, "version": "1.0.0", "startedBefore": "t0", "startedAfter": "t1", "branch": "b"})
    s = control.server("k" * 32, control.Shop(), 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{s.server_port}", headers={"authorization": "Bearer " + "k" * 32}, trust_env=False) as c:
        c.calls = calls
        yield c
    s.shutdown()
    s.server_close()


def order(**k):
    return {"operation": "rollback", "service": "payment-service", "run": str(uuid.uuid4()), "commit": NEW} | k


def test_the_agent_takes_back_exactly_one_commit_once(agent):
    o = order()
    r = agent.post("/run", json=o)
    assert r.status_code == 200 and r.json()["takenBack"] == NEW and agent.post("/run", json=o).json() == r.json() and agent.calls == [NEW]
    assert agent.post("/run", json=o | {"commit": OLD}).status_code == 409 and agent.calls == [NEW]


@pytest.mark.parametrize("bad", [{"commit": "main"}, {"commit": NEW + ";ls"}, {"commit": "--all"}, {"commit": ""}, {"service": "order-service"}, {"operation": "restart"}, {"operation": "push"}, {"branch": "x"}])
def test_the_agent_refuses_everything_else(agent, bad):
    assert agent.post("/run", json=order(**bad)).status_code == 400 and agent.calls == []


def test_a_rollback_needs_a_commit(agent):
    o = order()
    del o["commit"]
    assert agent.post("/run", json=o).status_code == 400 and agent.calls == []


# ---------- the pipeline, with a real Git repository ----------

@pytest.fixture()
def repository(tmp_path, monkeypatch):
    """Docker is replaced: what runs is the label of the last image that was started."""
    for name, folder in (("HOME", ""), ("SERVER", "payment.git"), ("WORK", "work"), ("BUILD", "build")):
        monkeypatch.setattr(pipeline, name, tmp_path / "shop" / folder)
    monkeypatch.delenv("AEGIS_CONNECTION_KEY", raising=False)
    monkeypatch.delenv("PYTHONPATH", raising=False)
    real, images, live, n = pipeline.run, {}, {}, [0]

    def run(*args, **k):
        if args[0] != "docker":
            return real(*args, **k)
        if args[1] == "build":
            labels = dict(args[i + 1].split("=", 1) for i, x in enumerate(args) if x == "--label")
            images[args[args.index("-t") + 1]] = {"commit": labels["shop.commit"], "version": labels["shop.version"]}
            return ""
        assert args[1] == "compose" and args[-1] == "payment-service" and "--no-build" in args
        n[0] += 1
        live.update(images[k["env"]["PAYMENT_IMAGE"]] | {"startedAt": f"2026-12-28T10:00:{n[0]:02d}.5Z", "health": "healthy", "image": k["env"]["PAYMENT_IMAGE"]})
        return ""

    monkeypatch.setattr(pipeline, "run", run)
    monkeypatch.setattr(pipeline, "_deployed", lambda: dict(live) or None)
    told = []
    tell = pipeline.tell
    monkeypatch.setattr(pipeline, "tell", lambda *a: (told.append(a), tell(*a)))
    pipeline.start()
    image, _ = pipeline.build(pipeline.git("rev-parse", "origin/main", cwd=pipeline._fetched()))
    pipeline.deploy(image)
    pipeline.told, pipeline.live = told, live
    yield pipeline


def charge(folder, method):
    r = subprocess.run([sys.executable, "-B", "-c", f"import payment; print(payment.charge({method!r}, 499)['receipt'])"], cwd=folder, capture_output=True, text=True)
    return r.stdout.strip() or r.stderr.strip().splitlines()[-1]


def test_the_whole_cycle_in_git(repository):
    p = repository
    first = p.live["commit"]
    assert charge(p.BUILD, "upi") == "Paid Rs 499.00 by upi"
    bad = p.push_release()
    p.pipeline(bad)  # the tests of the developer pass: nobody tested UPI
    assert (p.live["commit"], p.live["version"]) == (bad, "1.1.0")
    assert charge(p.BUILD, "card:hdfc") == "Paid Rs 499.00 by card, HDFC Bank" and "IndexError" in charge(p.BUILD, "upi")
    files, diff = p.changed(first, bad)
    assert "payment.py" in files and "+    bank = method.split" in diff and "test_payment" not in diff and "VERSION" not in diff
    out = p.take_back(bad)
    assert (out["takenBack"], out["version"], out["commit"]) == (bad, "1.0.0", p.live["commit"])
    assert charge(p.BUILD, "upi") == "Paid Rs 499.00 by upi"
    log_ = p.history()
    assert [x.split(": ", 1)[1] for x in log_.splitlines()] == ['Take back "Print the bank name on the receipt"', "Print the bank name on the receipt", "Payment service 1.0.0"]  # nothing was deleted from the history
    assert p.git("rev-parse", "origin/main", cwd=p.BUILD) == out["commit"] and p.told[-1][4] == f"takes back {bad[:7]}"
    again = p.push_release()  # for the next demo
    p.pipeline(again)
    assert p.live["version"] == "1.1.0" and p.take_back(again)["version"] == "1.0.0"


def test_aegis_the_agent_and_the_real_pipeline_understand_each_other(repository):
    """Nothing between AEGIS and Git is replaced here. The first live run failed exactly at this point, because the pipeline used another name for the new start time."""
    p = repository
    bad = p.push_release()
    p.pipeline(bad)
    s = control.server("k" * 32, control.Shop(), 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        out = executor.Shop(f"http://127.0.0.1:{s.server_port}", "k" * 32).run("rollback", "payment-service", str(uuid.uuid4()), 60, bad)
    finally:
        s.shutdown()
        s.server_close()
    assert out == {"operation": "rollback", "service": "payment-service", "state": "running", "startedBefore": "2026-12-28T10:00:02.5Z", "startedAfter": "2026-12-28T10:00:03.5Z", "version": "1.0.0", "commit": p.live["commit"], "takenBack": bad, "branch": f"aegis/take-back-{bad[:7]}"}


def test_only_the_live_and_newest_commit_can_go_back(repository):
    p = repository
    bad = p.push_release()
    with pytest.raises(p.Stopped, match="Another version is live") as e:
        p.take_back(bad)  # pushed, but not live yet
    assert not e.value.touched
    p.pipeline(bad)
    (p.WORK / "README.md").write_text("newer\n")
    p.git("commit", "-am", "Something newer")
    p.git("push", "--quiet", "origin", "main")
    with pytest.raises(p.Stopped, match="newer commits"):
        p.take_back(bad)
    for x in ("HEAD", "main", "--all", bad[:7]):
        with pytest.raises(p.Stopped):
            p.take_back(x)
    assert p.live["commit"] == bad


def test_a_version_that_fails_its_tests_never_goes_live(repository):
    p = repository
    before = dict(p.live)
    (p.WORK / "payment.py").write_text((p.WORK / "payment.py").read_text().replace("Paid", "Payd"))
    p.git("commit", "-am", "Typo")
    p.git("push", "--quiet", "origin", "main")
    with pytest.raises(p.Stopped, match="tests failed"):
        p.pipeline(p.git("rev-parse", "HEAD"))
    assert p.live == before and p.told == []


def test_the_message_of_the_pipeline_is_what_aegis_reads(repository, shop, app, monkeypatch):  # noqa: F811
    """The real sender and the real intake: no format is written twice by hand."""
    p, (a, _) = repository, shop
    bad = p.push_release()
    monkeypatch.setenv("AEGIS_CONNECTION_KEY", a.conn["key"])
    sent = []

    class Web:
        def open(self, ask_, timeout):
            r = app.client.post("/api/otlp/v1/logs", content=ask_.data, headers=dict(ask_.header_items())) if hasattr(app, "client") else a.post("/api/otlp/v1/logs", content=ask_.data, headers=dict(ask_.header_items()))
            sent.append(r)
            assert r.status_code == 200, r.text

            class Answer:
                status = r.status_code
                __enter__ = lambda s: s  # noqa: E731
                __exit__ = lambda *_: None  # noqa: E731
            return Answer()

    monkeypatch.setattr(p.urllib.request, "build_opener", lambda *_: Web())
    first = dict(p.live)
    p.build(bad)
    p.tell(bad, "1.1.0", first, (a.start - 20 * SEC).strftime("%Y-%m-%dT%H:%M:%S.5Z"))
    r = shot(a, investigated(a, confirm=False)["investigationId"])["releases"]
    assert len(sent) == 1 and len(r) == 1 and (r[0]["commit"], r[0]["previousCommit"], r[0]["version"], r[0]["previousVersion"], r[0]["title"], r[0]["takesBack"]) == (bad, first["commit"], "1.1.0", "1.0.0", "Print the bank name on the receipt", False)
    assert "+    bank = method.split" in r[0]["diff"] and recommended(a, "rollback-release")["executable"]


def test_the_pipeline_uses_no_shell_and_deletes_no_history():
    text = Path(pipeline.__file__).read_text(encoding="utf8")
    assert "shell=" not in text and "os.system" not in text and "filter-branch" not in text and '"origin", f"{new}:refs/heads/main"' in text and text.count('"--force"') == 1  # only its own branch


# ---------- the AI agent gets the change as evidence ----------

def test_the_agent_sees_the_changed_lines_but_a_change_alone_proves_nothing(bad_release):
    a, _ = bad_release
    content = shot(a, investigated(a)["investigationId"])
    ev = ai_agent.Evidence(content, [])
    ev.overview()
    got = ev.use("code_changes", {})["items"][0]
    assert got["id"] == "V1" and got["minutesBeforeTheStart"] == 0.3 and "+    bank = method.split" in got["changedLines"] and "@@" not in got["changedLines"] and "commit" not in got
    s = next(i for i, r in ev.seen.items() if r["table"] == "observed" and r["service"] == "payment-service")
    say = lambda ids: ai_agent.checked({"summary": "x", "causes": [{"service": "payment-service", "kind": "errors", "confidence": "high", "why": "The new version may be related.", "evidence": ids}]}, ev, [])  # noqa: E731
    good, alone = say(["V1", s]), say(["V1"])
    assert good["causes"][0]["supported"] and good["namesChange"] and "version 1.1.0 went live less than a minute before the start" in good["causes"][0]["evidence"][0]["text"]
    assert not alone["causes"][0]["supported"] and alone["causes"][0]["confidence"] == "low"


# ---------- the alert ----------

def firing(start, **more):
    labels = {"alertname": "Customers cannot order", "service": "api-gateway", "severity": "critical"}
    return {"version": "4", "groupKey": "shop/orders", "commonLabels": labels, "alerts": [{"status": "firing", "labels": labels, "startsAt": start, "annotations": {"summary": "41% of the orders failed"}}]} | more


def test_an_alert_with_a_connection_key_opens_an_incident_with_stored_telemetry(bad_release, monkeypatch):
    a, b = bad_release
    monkeypatch.delenv("AEGIS_WEBHOOK_TOKEN", raising=False)
    guard.limiter.reset()
    head, told = {"authorization": f"Bearer {a.conn['key']}"}, []
    monkeypatch.setattr(alerts, "opened", lambda *x: told.append(x))
    r = a.post(HOOK, json=firing((a.start + 5 * SEC).isoformat()), headers=head)
    assert r.status_code == 201, r.text
    a.iid = r.json()["incidentId"]
    again = a.post(HOOK, json=firing((a.start + 5 * SEC).isoformat()), headers=head)
    assert again.status_code == 200 and again.json() | {"created": True} == r.json()
    assert [(x[0], x[1], x[3]) for x in told] == [(a.org, a.iid, "critical")]  # once, and only the people of this company
    inc = next(i for i in a.get("/api/investigate").json()["incidents"] if i["id"] == a.iid)
    assert inc["scope"] == {"start": (a.start + 5 * SEC).isoformat(), "end": None, "environment": "lab", "source": "synthetic"} and inc["alerts"] == ["api-gateway: Customers cannot order - 41% of the orders failed"]
    assert a.iid not in {i["id"] for i in b.get("/api/investigate").json()["incidents"]}
    done = investigated(a)
    assert done["hypotheses"][0]["service"] == "payment-service" and recommended(a, "rollback-release")["executable"]


def test_wrong_keys_open_nothing(shop, monkeypatch):  # noqa: F811
    a, _ = shop
    monkeypatch.delenv("AEGIS_WEBHOOK_TOKEN", raising=False)
    guard.limiter.reset()
    n = a.sql("SELECT count(*) FROM incidents")
    for key in ("", "x", "aegis_it_" + "x" * 43, a.conn["key"] + "x"):
        assert a.post(HOOK, json=firing(a.start.isoformat()), headers={"authorization": f"Bearer {key}"}).status_code == 404
    monkeypatch.setenv("AEGIS_WEBHOOK_TOKEN", "hook-test-token")
    assert a.post(HOOK, json=firing(a.start.isoformat()), headers={"authorization": "Bearer aegis_it_" + "x" * 43}).status_code == 401
    assert a.delete(f"/api/telemetry/connections/{a.conn['id']}").status_code in (200, 204)
    assert a.post(HOOK, json=firing(a.start.isoformat()), headers={"authorization": f"Bearer {a.conn['key']}"}).status_code == 401
    assert a.sql("SELECT count(*) FROM incidents") == n


def test_the_start_of_an_alert_is_never_taken_blindly():
    now, c = datetime(2026, 12, 28, 12, tzinfo=timezone.utc), {"environment": "lab", "data_class": "synthetic"}
    at = lambda s: webhook.scope(s, c, now)["startedAt"]  # noqa: E731
    assert at("2026-12-28T17:20:00+05:30") == now - 10 * MIN and at("2026-12-28T11:50:00Z") == now - 10 * MIN
    assert at("") == at("nonsense") == at("2026-12-28T11:50:00") == at("2030-01-01T00:00:00Z") == now - SEC and at("0001-01-01T00:00:00Z") == now - timedelta(hours=5)


def test_the_alert_rule_waits_and_says_only_what_customers_feel():
    page = 'http_requests_total{method="POST",route="/orders",status_code="200"} 90.0\nhttp_requests_total{method="POST",route="/orders",status_code="502"} 10.0\nhttp_requests_total{method="POST",route="/orders",status_code="404"} 3.0\nhttp_requests_total{method="GET",route="/x",status_code="500"} 7.0\n'
    assert alert.count(page) == (103.0, 10.0)
    r, seen, total, failed = alert.Rule(), [], 0, 0
    for t in range(0, 400, 5):  # two orders a second; between 100 s and 250 s, 40% of them fail
        total += 10
        failed += 4 if 100 <= t < 250 else 0
        if e := r.step(t, total, failed):
            seen.append((e, t))
            if e == "firing":
                m = alert.message(r)
    assert [e for e, _ in seen] == ["firing", "resolved"] and 130 <= seen[0][1] <= 145 and 300 <= seen[1][1] <= 310
    assert "payment" not in json.dumps(m) and webhook.build_incident(m)["severity"] == "critical" and webhook.build_incident(m)["incident"]["alerts"][0].startswith("api-gateway: Customers cannot order")
    few = alert.Rule()
    assert not any(few.step(t, t / 30, t / 30) for t in range(0, 300, 5))  # a handful of orders is no alert
