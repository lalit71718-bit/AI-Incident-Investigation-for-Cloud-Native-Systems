from app import scaling


def base():
    import json
    return json.loads(scaling.FIXTURES.read_text(encoding="utf8"))[0]


def test_padding_reaches_size_and_keeps_signal():
    inc = scaling.padded(base(), 500)
    assert len(inc["telemetry"]) == 500 and {"l2", "e1", "s2"} <= {i["id"] for i in inc["telemetry"]}


def test_sent_tokens_are_bounded_while_full_grows():
    rows = scaling.measure(base(), [15, 150, 1500], live=False)
    assert rows[0]["itemsSent"] <= rows[0]["itemsIn"]
    assert rows[2]["fullTokensApprox"] > 10 * rows[1]["fullTokensApprox"] * 0.5
    assert rows[2]["itemsSent"] <= 120 and rows[2]["sentTokensApprox"] < rows[2]["fullTokensApprox"] / 5
    assert rows[2]["dropped"] > 0


def test_signal_survives_context_limit():
    from app.context import select_context
    sent, _ = select_context(scaling.padded(base(), 1500)["telemetry"])
    assert {"e1", "l2", "s2"} <= {i["id"] for i in sent}
