"""The AI agent with a scripted model: no real request is sent."""
import json
import time

import pytest
from test_detection import NAMES, shop  # noqa: F401
from test_tenancy import app, join, person  # noqa: F401

from app import ai_agent, figures, gemini, guard
from app.model_identity import from_rest

GOOD = {"summary": "Orders fail because rates fail.", "affected": [NAMES["web"], "ghost"], "steps": [{"what": "Look at the last change", "why": "It came first", "needsApproval": False}, {"what": "Restart it", "why": "May help"}], "missing": ["CPU"]}


def answer(*calls):
    return {"candidates": [{"content": {"role": "model", "parts": [{"functionCall": {"name": n, "args": a, "id": f"f{i}"}, "thoughtSignature": "sig"} for i, (n, a) in enumerate(calls)]}}], "modelVersion": "test-model"}


class Model:
    """Answers with the next item of the script. A function gets the evidence ids seen so far."""

    def __init__(self, *script):
        self.script, self.bodies = list(script), []

    def __call__(self, body, key, model, **kw):
        self.bodies.append(json.loads(json.dumps(body)))
        x = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(x, Exception):
            raise x
        x = x(json.dumps(body)) if callable(x) else x
        return x, gemini.GeminiReply("", 1, 1, calls=[from_rest(model, 200, 5, x)])


synthetic = pytest.mark.parametrize("shop", ["synthetic"], indirect=True)


@pytest.fixture()
def asked(shop, monkeypatch):  # noqa: F811
    """`go` breaks a service, lets the detection open an incident, and answers as the model."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("AEGIS_GEMINI_DAILY_CAP", "1000")
    monkeypatch.setattr(ai_agent, "PAUSE", 0)

    def go(model):
        monkeypatch.setattr(gemini, "post", model)
        shop.traffic(-40, 0)
        shop.traffic(0, 4, bad=2)
        for m in (0, 1, 2):
            shop.look(m)
        return next(i for i in shop.boss.get("/api/investigate").json()["incidents"] if i["source"] == "submitted")["id"]

    shop.go = go
    return shop


def wait(s, iid):
    for _ in range(100):
        d = s.boss.get(f"/api/incidents/{iid}/agent").json()
        if d["last"] and d["last"]["state"] != "running":
            time.sleep(0.1)
            return d["last"]
        time.sleep(0.05)
    raise AssertionError("no report")


def report(service, evidence, **more):
    return answer(("report", GOOD | {"causes": [{"service": service, "kind": "errors", "confidence": "high", "why": "It fails first.", "evidence": evidence}]} | more))


@synthetic
def test_it_starts_by_itself_reads_with_tools_and_the_report_is_checked(asked):
    def final(sent):
        assert '"service_details"' in sent and '"thoughtSignature": "sig"' in sent  # the model's own turn goes back unchanged
        return report(NAMES["below"], ["L1", "S99", "Z1"])

    m = Model(answer(("service_calls", {}), ("error_logs", {"service": "nobody"})), answer(("service_details", {"service": NAMES["below"]}),), final)
    iid = asked.go(m)
    r = wait(asked, iid)
    assert r["state"] == "done" and r["requests"] == 3 and r["model"] == "test-model"
    c = r["report"]["causes"][0]
    assert c["service"] == NAMES["below"] and r["report"]["agreement"] == "same"
    assert "S99" not in [e["id"] for e in c["evidence"]] and r["report"]["removed"] >= 2
    assert r["report"]["affected"] == [NAMES["web"]]
    assert [s["needsApproval"] for s in r["report"]["steps"]] == [False, True]  # what is not said to be safe needs approval
    head, lines, emails = asked.sent[-1]
    assert head == "The AI agent looked at it" and not emails and any("can be wrong" in x for x in lines)
    assert "Unknown service" in json.dumps(m.bodies[1])
    for secret in ("Blue Bakery", "ana@", "Suspected cause", "suspected cause", asked.boss.org):  # no names, and not what the rules concluded
        assert all(secret not in json.dumps(b["contents"]) for b in m.bodies), secret


@synthetic
def test_unsupported_and_invented_causes(asked):
    iid = asked.go(Model(report(NAMES["below"], ["nothing"])))
    c = wait(asked, iid)["report"]["causes"][0]
    assert c["confidence"] == "low" and not c["supported"] and c["evidence"] == []
    ev = ai_agent.Evidence({"about": [{"windows": {}}], "services": ["a"], "calls": []}, [])
    out = ai_agent.checked({"summary": "x", "causes": [{"service": "ghost"}, "text", {"service": ["a"]}], "steps": "no", "missing": [1]}, ev, ["a"])
    assert out["causes"] == [] and out["agreement"] == "only the rules" and out["steps"] == out["missing"] == []


@synthetic
@pytest.mark.parametrize("script,says", [
    (gemini.GeminiError("x", 429, calls=[from_rest("m", 429, 1)]), "limit"), (gemini.GeminiError("x", 500), "did not answer"), ({"candidates": []}, "no usable answer"), (answer(("service_calls", {})), "did not finish"),
    (answer(("report", {})), "no usable answer"), (RuntimeError("SECRET"), "stopped with an error")])
def test_when_the_model_fails_the_rules_stay(asked, script, says):
    iid = asked.go(Model(script))
    r = wait(asked, iid)
    assert r["state"] == "failed" and says in r["problem"] and "SECRET" not in json.dumps(r) and r["report"] is None
    assert len(asked.boss.get(f"/api/incidents/{iid}/runs").json()["runs"]) == 1
    assert [h for h, _, _ in asked.sent if "AI agent" in h] == []


def test_real_data_is_never_sent(asked):
    m = Model(report(NAMES["below"], []))
    iid = asked.go(m)
    d = asked.boss.get(f"/api/incidents/{iid}/agent").json()
    r = asked.boss.post(f"/api/incidents/{iid}/agent")
    assert d["last"] is None and "real data" in d["whyNot"] and r.status_code == 409 and m.bodies == []


@synthetic
def test_who_may_ask_and_limits(asked, app, monkeypatch):  # noqa: F811
    iid = asked.go(Model(report(NAMES["below"], [])))
    wait(asked, iid)
    assert asked.boss.post(f"/api/incidents/{iid}/agent").status_code == 202
    wait(asked, iid)
    stranger = person(app, "eve", "Other Ltd")
    assert stranger.get(f"/api/incidents/{iid}/agent").status_code == 404 and stranger.post(f"/api/incidents/{iid}/agent").status_code == 404
    monkeypatch.setattr(guard, "daily_gemini_cap", lambda: 3)
    r = asked.boss.post(f"/api/incidents/{iid}/agent")
    assert r.status_code == 429 and "not affected" in r.json()["error"]
    monkeypatch.delenv("GEMINI_API_KEY")
    assert asked.boss.post(f"/api/incidents/{iid}/agent").status_code == 409


@synthetic
def test_no_cause_is_asked_again_once(asked):
    none = answer(("report", GOOD | {"causes": []}))
    m = Model(none)
    r = wait(asked, asked.go(m))
    assert r["state"] == "done" and r["requests"] == 2 and r["report"]["causes"] == [] and r["report"]["agreement"] == "only the rules"
    assert "You named no cause" in json.dumps(m.bodies[1]) and NAMES["below"] not in json.dumps(m.bodies[1]["contents"][-1])  # no hint which one


def test_a_code_change_is_always_called_a_hint():
    change = {"repo": "x/y", "minutes": 2, "message": "Change rates", "files": ["mango-rates/a.py"], "services": ["a"], "after": False}
    ev = ai_agent.Evidence({"about": [{"windows": {}}], "services": ["a"], "calls": []}, [change])
    raw = GOOD | {"summary": "A recent change broke it.", "causes": [{"service": "a", "kind": "errors", "confidence": "high", "why": "Bug", "evidence": ["G1"]}]}
    assert not ai_agent.checked(raw, ev, [])["namesChange"]  # the agent never saw it
    ev.use("code_changes", {})
    out = ai_agent.checked(raw, ev, [])
    assert out["namesChange"] and ai_agent.CHANGE in ai_agent.message(out) and "author" not in json.dumps(ev.changes)


def test_numbers_that_no_tool_returned_are_shown():
    rows = [{"id": "Q1", "table": "requests", "service": "pay", "requests": 54, "serverErrors": 21, "p95Ms": 1503.8}, {"id": "A1", "table": "observed", "service": "pay", "text": "pay: 21 of 54 requests failed (before: 0%)"}]
    ok = "21 of 54 requests failed, which is 39%. The slowest took 1504 ms, so 1.5 s. About 60 requests came in, more than 20% failed, and callers saw 500 errors. It began 3 minutes ago."
    assert figures.unread(ok, rows) == []
    assert figures.unread("22 requests failed (45%) and it took 900 ms; 21 out of 60 calls", rows) == ["45%", "900 ms", "21 out of 60", "22 requests"]
    ev = ai_agent.Evidence({"about": [{"windows": {}}], "services": ["pay", "shop"], "calls": []}, [])
    ev.seen = {r["id"]: r for r in rows}
    out = ai_agent.checked({"summary": "21 requests failed.", "causes": [{"service": "pay", "kind": "errors", "confidence": "high", "why": "99 requests failed.", "evidence": ["Q1"]}]}, ev, [])
    assert out["numbers"] == ["99 requests"] and any("99 requests" in x for x in ai_agent.message(out))
