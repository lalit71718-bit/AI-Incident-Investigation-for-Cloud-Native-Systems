"""Which service an error line is about, and whether the numbers in an answer are in its evidence. Invented data, no network."""
import json

import pytest
from synthetic import CALM, _build, incident, p95

from app import sop
from app.depmap import build_map
from app.figures import wrong_figures
from app.gemini import GeminiReply
from app.investigate import investigate


def lines(text, at="shop"):
    return _build([("log", at, text), ("log", "stock", "INFO ok"), ("log", "orders", "INFO ok"), ("log", "shop", "INFO ok"), ("log", "stock-db", "INFO ok")])


def about(items):
    finding = sop.run_checks([], items, build_map(items))[-1]["finding"]
    return finding.split("calls to ")[1].split(",")[0] if "calls to " in finding else None


# The two lists were written before the patterns.
@pytest.mark.parametrize(("text", "to"), [
    ("ERROR calling stock failed: no route", "stock"), ("ERROR stock refused the connection", "stock"), ("ERROR stock connection refused", "stock"),
    ("ERROR stock timed out after 3 attempts", "stock"), ("ERROR stock request timed out", "stock"), ("ERROR upstream stock unavailable", "stock"), ("ERROR stock is unavailable", "stock"),
    ("ERROR stock answered 500", "stock"), ("ERROR stock returned HTTP 503", "stock"), ("ERROR stock did not respond", "stock"), ("ERROR no response from stock", "stock"),
    ("ERROR failed to reach stock", "stock"), ("ERROR could not connect to stock", "stock"), ("ERROR cannot reach StockService", "stock"), ("ERROR connection to stock-db lost", "stock-db"),
    ("ERROR connection refused by stock", "stock"), ("ERROR timeout waiting for stock", "stock"), ("ERROR stock:8080 connection reset", "stock"), ('ERROR service "stock" is unreachable', "stock"),
])
def test_line_is_about_the_other_service(text, to):
    assert about(lines(text)) == to


@pytest.mark.parametrize("text", [
    "ERROR cannot open file", "ERROR stock level is negative", "ERROR invalid stock id 500", "ERROR shop refused the connection", "ERROR payments refused the connection",
    "ERROR connection from stock refused: too many clients", "ERROR refused request from stock", "ERROR client stock timed out", "ERROR orders table is locked",
    "ERROR request timed out", "ERROR connection refused", "ERROR could not save orders", "INFO stock refused the connection", "WARN stock timed out, retry succeeded",
])
def test_line_does_not_blame_another_service(text):
    items = lines(text)
    assert about(items) is None
    if "INFO" in text or "retry" in text:
        assert build_map(items)["edges"] == [] and investigate({"id": "x", "title": "t", "window": "w", "alerts": ["a"], "telemetry": items}, allow_gemini=False)["hypotheses"] == []


# ---------- numbers ----------
ITEMS = _build([p95("rates", 4, 900), ("span", "rates", "GetRate", 1180), p95("shop", 9, 950), ("metric", "rates", "memory_percent (normal: 40)", 96.4), ("log", "rates", "ERROR gave up after 30 s")])


def answer(text, *cited):
    return {"title": "", "service": "rates", "rationale": text, "evidence": [{"id": i["id"], "service": i["service"], "verified": True, "item": i} for i in ITEMS if i["id"] in (cited or ("m1", "s2", "m4", "l5"))]}


@pytest.mark.parametrize("text", [
    "latency is 900 ms", "latency is 900ms (normal: 4 ms)", "0.9 s instead of 4 ms", "a request took 1.2 seconds", "a request took 1,180 ms", "about 1 second", "~1200 ms", "nearly 1000 ms",
    "more than 500 ms", "over 1 second", "under 2 s", "memory at 96%", "memory at 96.4 percent", "gave up after 30 s", "gave up after 30 seconds", "896 ms slower", "increased by 896 ms", "a 225x rise", "a 95% increase",
    "version 42 returned HTTP 500 for 3 of 4 calls", "see m1 and s2", "p95 latency", "compared to the normal value of 4", "no numbers at all",
])
def test_right_or_unchecked_numbers_give_no_warning(text):
    assert wrong_figures(answer(text), ITEMS) == []


@pytest.mark.parametrize(("text", "part"), [
    ("latency is 950 ms", "950 ms is not in the cited evidence, but in an item of shop"), ("latency is 800 ms", "800 ms is not in the collected data"), ("latency of 90 s", "90 s"),
    ("memory at 69%", "69%"), ("against a normal of 40 ms", "40 ms"), ("0.8 seconds", "0.8 seconds"), ("about 3 seconds", "3 seconds"), ("normal value of 70", "normal value of 70"),
])
def test_wrong_number_gives_a_warning(text, part):
    [w] = wrong_figures(answer(text), ITEMS)
    assert part in w


def test_a_wrong_number_is_named_once_and_only_against_cited_items():
    assert len(wrong_figures(answer("800 ms, yes 800 ms"), ITEMS)) == 1
    assert "not in the cited evidence, but in an item of rates" in wrong_figures(answer("took 1180 ms", "m1"), ITEMS)[0]
    assert wrong_figures({**answer("800 ms"), "evidence": []}, ITEMS) == []  # nothing is cited: the status already says so


def test_the_warning_reaches_the_result_and_changes_neither_status_nor_confidence(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("AEGIS_AGENT", raising=False)
    reply = [{"title": "Slow stock-db", "service": "stock-db", "confidence": "high", "rationale": "950ms vs normal 3ms", "evidence": [{"id": "m1", "service": "stock-db"}]}]
    inc = incident(("x", "", [p95("stock-db", 3, 900), p95("stock", 9, 950), *CALM[-1:]], []))
    h = investigate(inc, gemini=lambda *a: GeminiReply(json.dumps(reply)))["hypotheses"][0]
    assert (h["status"], h["confidence"]) == ("confirmed-by-verifier", "high") and h["figures"] == ["950 ms is not in the cited evidence, but in an item of stock."]
    assert "figures" not in investigate(inc, allow_gemini=False)["hypotheses"][0]
