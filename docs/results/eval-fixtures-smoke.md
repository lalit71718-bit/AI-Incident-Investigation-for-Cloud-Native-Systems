# AEGIS evaluation (2026-12-10T20:51:49.274429+00:00)

Scope: fixtures+collected. Scenarios scored: 2. Model: gemini-2.5-flash.

| Metric | Raw-log baseline | AEGIS |
|---|---|---|
| Top-1 | 100% | 100% |
| Top-3 | 100% | 100% |
| Citation validity (refs that exist and match) | not applicable (no citations) | 100% (13/13) |
| Hypotheses fully verified | not applicable | 5/5 |
| Model failures / retries | 0 | 0 / 0 |

| Fault | Truth | AEGIS (mode) | Baseline |
|---|---|---|---|
| fixture-checkout | paymentservice | rank 1 (gemini) | rank 1 |
| fixture-cart | cartservice | rank 1 (gemini) | rank 1 |

Not evaluated (no collected run):
F01, F02, F03, F04, F05, F06, F07, F08, F09, F10, F11, F12

- Set GEMINI_PRICE_IN_PER_M and GEMINI_PRICE_OUT_PER_M to report cost; none is assumed.
- Scope includes synthetic fixtures (smoke test). These are not evidence of real-world accuracy.
- No harness-collected incident with ground truth exists yet; run the fault harness (harness/README.md).
- 12 of 12 catalogued faults have no collected run and were NOT evaluated.
