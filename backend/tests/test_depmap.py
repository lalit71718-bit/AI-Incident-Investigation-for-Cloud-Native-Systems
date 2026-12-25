import json
from pathlib import Path

from app.depmap import build_map, infer_calls, norm, trouble

ROOT = Path(__file__).resolve().parents[2]


def it(kind, service, text, value=None, id="x"):
    return {"id": id, "kind": kind, "service": service, "ts": "0", "text": text, **({} if value is None else {"value": value})}


def test_names_match_across_styles():
    assert norm("PaymentService") == norm("payment-service") == norm("payment") == "payment"


def test_calls_are_inferred_only_between_services_in_the_data():
    items = [it("span", "checkout", "oteldemo.PaymentService/Charge [error]", 50), it("span", "payment", "oteldemo.PaymentService/Charge", 5), it("span", "payment", "oteldemo.GhostService/Go", 5)]
    assert infer_calls(items) == [{"from": "checkout", "to": "payment", "calls": 1, "errors": 1, "maxMs": 50}]


def test_trouble_uses_normal_values_and_ignores_export_noise():
    assert trouble(it("metric", "a", "p95_latency_ms (normal: 4000)", 5000)) is None
    assert trouble(it("metric", "a", "p95_latency_ms (normal: 100)", 900)) == "latency above normal"
    assert trouble(it("log", "a", 'ERROR traces export: Post "http://otel-collector:4318": exporter export timeout')) is None
    assert trouble(it("log", "a", "ERROR card declined")) == "error log"


def test_unreachable_service_without_telemetry_is_the_deepest():
    m = build_map([it("span", "checkout", "PlaceOrder [error]", 10)], [{"from": "checkout", "to": "payment", "calls": 3, "errors": 3}])
    assert m["source"] == "measured" and m["deepest"] == ["payment"]


def test_inferred_calls_never_claim_where_the_trouble_stops():
    m = build_map([it("span", "checkout", "oteldemo.PaymentService/Charge [error]", 50), it("log", "payment", "ERROR card declined")])
    assert m["source"] == "inferred" and m["edges"] and m["deepest"] == []


def test_call_cycle_does_not_hang_and_tooling_is_left_out():
    deps = [{"from": "a", "to": "b", "errors": 1}, {"from": "b", "to": "a", "errors": 1}, {"from": "a", "to": "otel-collector", "errors": 5}]
    m = build_map([], deps)
    assert m["deepest"] == [] and {n["service"] for n in m["nodes"]} == {"a", "b"}


def test_fixtures_point_at_the_known_cause():
    fx = json.loads((ROOT / "backend/app/fixtures.json").read_text(encoding="utf8"))
    assert [build_map(f["telemetry"], f["dependencies"])["deepest"] for f in fx] == [["paymentservice"], ["cartservice"]]


def test_api_returns_the_map(test_db_url, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app import config, main

    monkeypatch.setattr(config, "DATABASE_URL", test_db_url)
    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with TestClient(main.app) as c:
        m = c.post("/api/investigate", json={"incidentId": "inc-checkout-latency"}).json()["serviceMap"]
    assert m["source"] == "measured" and m["deepest"] == ["paymentservice"] and len(m["edges"]) == 5
