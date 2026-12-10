from app import context
from app.investigate import investigate
from app import gemini
import json


def mk(n, kind="log", service="pay", text="INFO ok {}", value=None):
    d = {"id": f"{kind[0]}{n}", "kind": kind, "service": service, "ts": "0", "text": text.format(n)}
    if value is not None:
        d["value"] = value
    return d


def test_repeated_lines_collapse_and_keep_first_id():
    items = [mk(i, text="INFO GetCart ok {}ms") for i in range(50)]
    out, st = context.select_context(items)
    assert len(out) == 1 and out[0]["id"] == "l0" and "(x50 similar lines)" in out[0]["text"]
    assert st["itemsIn"] == 50 and st["collapsed"] == 49 and st["dropped"] == 0


def test_over_budget_keeps_high_signal_and_reports_drops():
    noise = [mk(i, text=f"INFO distinct message number {i} {'x' * i}") for i in range(200)]
    signal = [mk(900, kind="event", text="config changed"), mk(901, text="ERROR boom"), mk(902, kind="span", text="Charge", value=2800)]
    out, st = context.select_context(noise + signal, limit=20)
    ids = {i["id"] for i in out}
    assert {"e900", "l901", "s902"} <= ids and len(out) == 20
    assert st["dropped"] == st["itemsIn"] - st["collapsed"] - 20 and st["itemsSent"] == 20
    assert [i["id"] for i in out] == [i["id"] for i in noise + signal if i["id"] in ids]  # original order kept


def test_long_text_is_truncated():
    out, _ = context.select_context([mk(1, text="ERROR " + "a" * 1000)])
    assert len(out[0]["text"]) <= context.MAX_TEXT + 1


def test_investigate_reports_context_and_citations_still_verified_against_full_window(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("AEGIS_MAX_CONTEXT_ITEMS", "10")
    monkeypatch.delenv("AEGIS_AGENT", raising=False)
    items = [mk(i, text=f"INFO distinct line {i} {'y' * i}") for i in range(40)] + [mk(500, text="ERROR timeout")]
    inc = {"id": "x", "title": "t", "window": "w", "alerts": ["a"], "telemetry": items}
    seen = {}

    def fake(prompt, key, model):
        seen["p"] = prompt
        ans = [{"title": "t", "service": "pay", "confidence": "high", "rationale": "r", "evidence": [{"id": "l500", "service": "pay"}, {"id": "l3", "service": "pay"}]}]
        return gemini.GeminiReply(json.dumps(ans), 50, 5, retries=2, waited_s=1.8)

    r = investigate(inc, gemini=fake)
    assert r["context"]["itemsIn"] == 41 and r["context"]["itemsSent"] == 10 and r["context"]["dropped"] > 0
    assert "l500" in seen["p"] and r["waitedMs"] == 1800 and r["retries"] == 2
    assert any(s["name"] == "Context control" for s in r["steps"])
    ev = r["hypotheses"][0]["evidence"]
    assert ev[0]["verified"] is True  # sent and cited


def test_failure_reports_retries_and_wait(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.delenv("AEGIS_AGENT", raising=False)

    def boom(*a, **k):
        raise gemini.GeminiError("Gemini request failed (HTTP 429) after 3 retries", 429, 3, 4.2)

    inc = {"id": "x", "title": "t", "window": "w", "alerts": ["a"], "telemetry": [mk(1, text="ERROR x")]}
    r = investigate(inc, gemini=boom)
    assert r["failed"] and r["retries"] == 3 and r["waitedMs"] == 4200 and r["mode"] == "offline-heuristic"
