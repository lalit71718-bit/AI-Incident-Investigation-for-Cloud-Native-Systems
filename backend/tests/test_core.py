from app import core


def it(kind, service, text, value=None, id="x"):
    d = {"id": id, "kind": kind, "service": service, "ts": "00:00:00", "text": text}
    if value is not None:
        d["value"] = value
    return d


def test_redaction_removes_secrets():
    t = core.redact("Authorization: Bearer sk_live_9f8a7b6c5d4e3f2a1b0c user=jane.doe@example.com")
    assert "sk_live" not in t and "jane.doe" not in t
    assert "[REDACTED_EMAIL]" in t and "Bearer [REDACTED]" in t
    assert core.redact("api_ABCDEFGH12345 ok") == "[REDACTED_KEY] ok"
    assert core.redact("plain text") == "plain text"


def test_verifier_flags_fabricated_and_mismatched_ids():
    items = [it("log", "pay", "ERROR", id="l1")]
    r = core.verify_evidence([{"id": "l1", "service": "pay"}, {"id": "zz"}, {"id": "l1", "service": "cart"}], items)
    assert [e["verified"] for e in r] == [True, False, False]
    assert "does not exist" in r[1]["reason"] and "does not match" in r[2]["reason"]


def test_finalize_status_and_confidence_downgrade():
    items = [it("log", "pay", "ERROR", id="l1")]
    good = {"title": "a", "service": "pay", "confidence": "high", "rationale": "r", "evidence": [{"id": "l1", "service": "pay"}]}
    part = {**good, "evidence": [{"id": "l1"}, {"id": "nope"}]}
    none = {**good, "evidence": [{"id": "nope"}]}
    empty = {**good, "evidence": []}
    g, p, n, e = core.finalize([good, part, none, empty], items)
    assert (g["status"], g["confidence"]) == ("confirmed-by-verifier", "high")
    assert (p["status"], p["confidence"]) == ("hypothesis", "low")
    assert n["status"] == "unsupported" and e["status"] == "unsupported"


def test_offline_ranks_payment_for_checkout_fixture():
    import json, pathlib
    fx = json.loads((pathlib.Path(__file__).parent.parent / "app" / "fixtures.json").read_text(encoding="utf8"))
    h = core.offline_hypotheses(fx[0]["telemetry"])
    assert h[0]["service"] == "paymentservice"
    assert all(e["id"] for x in h for e in x["evidence"])


def test_intake_parse_and_limits():
    items, skipped = core.parse_telemetry_text("10:02:14 [log] Payment: ERROR timeout\n10:03 [metric] payment: p95_latency_ms = 2890\njunk\n[span] cart: GetCart = 38")
    assert [i["id"] for i in items] == ["l1", "m1", "s1"] and skipped == 1
    assert items[1]["value"] == 2890 and items[1]["ts"] == "10:03:00" and items[0]["service"] == "payment"
    assert not core.validate_intake("", ["a"], "")["ok"]
    assert not core.validate_intake("t", [], "")["ok"]
    assert not core.validate_intake("t", ["a"], "x\n" * 201)["ok"]
    assert core.validate_intake("t", "a\nb", "")["ok"]


def test_gate():
    assert core.check_transition("no-diagnosis", "approve")
    assert core.check_transition("confirmed", "approve") is None
    assert core.check_transition("rejected", "approve")
    assert core.check_transition("approved", "block")
    assert core.gate_state(["confirm", "approve"]) == "approved"
    assert core.gate_state(["confirm", "approve", "investigation_run"]) == "no-diagnosis"
    assert core.check_transition("confirmed", "recovery_check")
    assert core.check_transition("approved", "recovery_check") is None


def test_recovery():
    before = [it("log", "pay", "ERROR slow"), it("log", "pay", "WARN slow"), it("span", "pay", "Charge", 2840)]
    assert core.compare_recovery(before, [it("span", "pay", "Charge", 90)], "pay")["verdict"] == "recovered"
    assert core.compare_recovery(before, [it("log", "pay", "ERROR"), it("span", "pay", "Charge", 2700)], "pay")["verdict"] == "not-recovered"
    assert core.compare_recovery(before, [], "pay")["verdict"] == "inconclusive"
    assert core.compare_recovery([], [it("span", "pay", "Charge", 90)], "pay")["verdict"] == "inconclusive"


def test_offline_analyzer_discounts_what_a_service_normally_shows():
    def item(i, svc, v, base=None):
        d = {"id": i, "kind": "metric", "service": svc, "ts": "10:00:00", "text": "p95_latency_ms", "value": v}
        if base is not None:
            d["baseline"] = base
        return d

    # product-catalog is always slow (control 9000); ad is slow only now (control 100).
    items = [item("m1", "product-catalog", 9500, 9000), item("m2", "ad", 3000, 100), item("m3", "cart", 40, 40)]
    assert core.offline_hypotheses(items)[0]["service"] == "ad"
    # Without control values the always-slow service looks guilty, as before.
    plain = [{k: v for k, v in i.items() if k != "baseline"} for i in items]
    assert core.offline_hypotheses(plain)[0]["service"] == "product-catalog"
