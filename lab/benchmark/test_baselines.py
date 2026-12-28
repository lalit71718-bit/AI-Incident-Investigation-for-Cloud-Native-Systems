"""The comparison of the rules with the simple guesses must count every answer, also the bad ones. No server, no key, no model."""
import json

from baselines import HERE, judge, simple, table
from render import render

T = 1_700_000_000 * 10**9
KNOWN = {s["id"]: s for s in json.loads((HERE / "scenarios.json").read_text(encoding="utf-8"))["scenarios"]}


def guess(n):
    return simple(render(KNOWN[n], T, "benchmark"), T, T + KNOWN[n]["incident_s"] * 10**9)


def test_the_baselines_are_fair_but_simple():
    assert guess("S01") == {"errorLines": [], "worst": []}  # a healthy shop: no false alarm by construction
    assert guess("S02")["worst"] and guess("S02")["errorLines"] == []  # slow, without error lines
    assert guess("S03")["errorLines"] and guess("S03")["worst"]


def test_only_exactly_the_right_answer_counts():
    want = [["pay", "errors"]]
    assert judge([["pay", "errors"]], want) == {"service": True, "kind": True, "wrongService": False}
    assert judge([["pay", "slow"]], want) == {"service": True, "kind": False, "wrongService": False}
    assert judge([["pay", "errors"], ["shop", "slow"]], want) == {"service": False, "kind": False, "wrongService": True}
    assert judge([], want) == {"service": False, "kind": False, "wrongService": False}
    assert judge([], []) == {"service": True, "kind": True, "wrongService": False} and not judge([["pay", "slow"]], [])["service"]


def row(want, rules):
    named = {"rules": rules, "errorLines": [], "worst": want[:1]}
    return {"run": "x", "want": want, "named": named, "right": {k: judge(v, want) for k, v in named.items()}}


def test_the_table_counts_what_went_wrong():
    pay = [["pay", "errors"]]
    t = table([row(pay, pay), row(pay, [["shop", "errors"]]), row([], pay), {"run": "y", "notDone": "RuntimeError: x"}])
    assert "| Fixed rules of AEGIS | 1 of 2 | 1 of 2 | 1 of 2 | 1 of 1 |" in t and "Faults and quiet times: 4. Not done: 1." in t
