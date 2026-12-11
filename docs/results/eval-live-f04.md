# AEGIS evaluation (2026-12-11T04:40:55.558258+00:00)

Scope: collected. Scenarios scored: 1. Model: gemini-2.5-flash.

| Metric | Raw-log baseline | AEGIS |
|---|---|---|
| Top-1 | 0% | 0% |
| Top-3 | 0% | 0% |
| Citation validity (refs that exist and match) | not applicable (no citations) | 100% (9/9) |
| Hypotheses fully verified | not applicable | 3/3 |
| Model failures / retries | 0 | 0 / 0 |

| Fault | Truth | AEGIS (mode) | Baseline |
|---|---|---|---|
| F04 | payment | MISS (gemini) | MISS |

Not evaluated (no collected run):
F01, F02, F03, F05, F06, F07, F08, F09, F10, F11, F12

- Set GEMINI_PRICE_IN_PER_M and GEMINI_PRICE_OUT_PER_M to report cost; none is assumed.
- 11 of 12 catalogued faults have no collected run and were NOT evaluated.
