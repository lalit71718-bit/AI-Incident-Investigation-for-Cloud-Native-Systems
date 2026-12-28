"""The comparison of Gemini with the rules and the baselines must count every answer, also the bad ones. No server, no key, no model."""
import json

from opinion import HERE, judge, simple, table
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


def row(want, gemini, state="answered", agreement="same", **more):
    named = {"rules": want, "gemini": gemini, "errorLines": [], "worst": want[:1]}
    return {"run": "x", "want": want, "named": named, "right": {k: judge(v, want) for k, v in named.items() if v is not None}, "agreement": agreement, "state": state, "cited": 3, "invented": 1, "wrongNumbers": 0, "marked": False, "seconds": 2.0,
            "tokensIn": 4000, "tokensOut": 50, "tokensThinking": 50, "served": "m", "prompt": "opinion-1"} | more


def test_the_table_counts_what_went_wrong():
    pay = [["pay", "errors"]]
    rows = [row(pay, pay), row(pay, [["shop", "errors"]], agreement="different"), row([], pay, agreement="only-gemini"), row(pay, None, "failed", None, tokensIn=None), {"run": "y", "notDone": "RuntimeError: x"}]
    t = table(rows, 1.0, 2.0)
    assert "| Gemini, second opinion | 1 of 2 | 1 of 2 | 1 of 2 | 1 of 1 |" in t and "| Fixed rules of AEGIS | 2 of 2 | 2 of 2 | 0 of 2 | 0 of 1 |" in t
    assert "Questions: 5. Answered in the agreed form: 3. Other answers: 0. No answer: 1. Not done: 1." in t
    assert "same answer 1 times; it was right 1 times. They differed 2 times; then the rules were right 2 times and Gemini 0 times." in t
    t2 = table([{k: v for k, v in r.items() if k in ("run", "want", "right")} | {"state": "not asked"} for r in (row(pay, None), row([], None))])
    assert "Gemini, second" not in t2 and "| Fixed rules of AEGIS | 1 of 1 | 1 of 1 | 0 of 1 | 0 of 1 |" in t2 and "Gemini was not asked" in t2
    assert "9 of 12" in t and "0.0126 USD for all" in t
