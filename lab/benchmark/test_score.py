"""The scorer must notice every kind of wrong answer. No database and no scenario data needed."""
import copy

import pytest
from live import plan
from score import NAMES, score, table

IMPACT = [{"service": "b", "label": "direct"}, {"service": "a", "label": "indirect"}]
WANT = {"answer": "suspected cause", "observed": [{"service": "c", "signal": "errors"}], "causes": [{"service": "c", "failure": "errors", "direct": ["b"], "indirect": ["a"]}], "unaffected": ["d"], "recovery_s": 120}
GOOD = {"answer": "suspected cause", "problems": [{"causes": [{"service": "c", "failure": "errors", "impact": IMPACT}, {"service": "b", "failure": "errors", "impact": []}]}], "observed": [{"service": "c", "signal": "errors"}],
        "services": [{"service": x, "status": "abnormal"} for x in "abc"] + [{"service": "d", "status": "normal"}], "timeline": {"recovery": {"status": "recovered", "secondsAfterStart": 125}}}
NONE = {"answer": "no fault found", "observed": [], "causes": [], "unaffected": list("abcd"), "recovery_s": None}
QUIET = {"answer": "no fault found", "problems": [], "observed": [], "services": [{"service": x, "status": "normal"} for x in "abcd"], "timeline": {"recovery": {"status": "not needed", "secondsAfterStart": None}}}
PROOF = {"checked": 9, "wrong": []}


def missed(want, a, proof=PROOF, same=True, interval=10):
    return [n for n, c in score(want, a, proof, same, interval).items() if c["ok"] is False]


def change(a, f):
    a = copy.deepcopy(a)
    f(a)
    return a


def first(a):
    return a["problems"][0]["causes"][0]


def test_right_answers():
    assert missed(WANT, GOOD) == [] and missed(NONE, QUIET) == []
    assert [n for n, c in score(NONE, QUIET, PROOF, True, 10).items() if c["ok"] is None] == ["root cause", "direct impact", "indirect impact", "observed signals", "recovery"]


@pytest.mark.parametrize(("f", "noticed"), [
    (lambda a: first(a).update(service="b"), ["root cause", "direct impact", "indirect impact"]),
    (lambda a: first(a).update(failure="slow"), ["root cause", "direct impact", "indirect impact"]),
    (lambda a: a["problems"][0]["causes"].reverse(), ["root cause", "direct impact", "indirect impact"]),
    (lambda a: a["problems"].append({"causes": [{"service": "b", "failure": "slow", "impact": []}]}), ["root cause"]),
    (lambda a: a.update(problems=[], answer="insufficient evidence"), ["root cause", "direct impact", "indirect impact"]),
    (lambda a: first(a)["impact"].pop(0), ["direct impact"]),
    (lambda a: first(a)["impact"][1].update(label="possibly affected"), ["indirect impact"]),
    (lambda a: first(a)["impact"].append({"service": "d", "label": "direct"}), ["direct impact", "false positives"]),
    (lambda a: a["services"][3].update(status="abnormal"), ["false positives"]),
    (lambda a: a.update(observed=[]), ["observed signals"]),
    (lambda a: a["timeline"]["recovery"].update(secondsAfterStart=141), ["recovery"]),
    (lambda a: a["timeline"]["recovery"].update(status="not shown", secondsAfterStart=None), ["recovery"])])
def test_every_wrong_answer_is_noticed(f, noticed):
    assert missed(WANT, change(GOOD, f)) == noticed


def test_wrong_answers_without_a_cause():
    assert missed(NONE, GOOD) == ["false positives", "recovery"]
    assert missed(NONE, change(QUIET, lambda a: a.update(answer="insufficient evidence"))) == ["false positives"]
    assert missed(WANT, GOOD, {"checked": 9, "wrong": ["S1"]}, False) == ["evidence", "repeatability"] and missed(WANT, GOOD, {"checked": 0, "wrong": []}) == ["evidence"]


def test_the_table_names_the_missed_runs():
    r = [{"run": "X-1", "checks": score(WANT, GOOD, PROOF, True, 10)}, {"run": "X-2", "checks": score(WANT, change(GOOD, lambda a: a.update(observed=[])), PROOF, True, 10)}]
    assert "| Observed signals | 1 of 2 | X-2 |" in table(r) and len(table(r).splitlines()) == 2 + len(NAMES)


def test_the_plan_holds_all_thirty_runs():
    runs = [r["run"] for s in plan() for r in s]
    assert len(set(runs)) == 30 and all(len({r["scenario"]["id"] for r in s}) == 3 for s in plan())
