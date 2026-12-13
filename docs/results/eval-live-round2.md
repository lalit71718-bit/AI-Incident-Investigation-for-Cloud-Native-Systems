# AEGIS evaluation (2026-12-13T08:04:14.903915+00:00)

Scope: collected. Scenarios scored: 10. Model: gemini-2.5-flash.

| Metric | Rule-based (no model) | Raw-log Gemini baseline | AEGIS |
|---|---|---|---|
| Top-1 | 0% | 10% | 10% |
| Top-3 | 10% | 10% | 30% |
| Citation validity (refs that exist and match) | not applicable | not applicable (no citations) | 100% (94/94) |
| Hypotheses fully verified | not applicable | not applicable | 30/30 |
| Model failures / retries | n/a | 0 | 1 / 3 |

| Fault | Truth | AEGIS (mode) | Raw-log baseline | Rule-based |
|---|---|---|---|---|
| F01 | ad | MISS (gemini) | MISS | MISS |
| F02 | ad | rank 1 (gemini) | rank 1 | MISS |
| F04 | payment | MISS (gemini) | MISS | MISS |
| F05 | product-catalog | MISS (gemini) | MISS | MISS |
| F06 | cart | MISS (gemini) | MISS | MISS |
| F07 | ad | rank 3 (gemini) | MISS | MISS |
| F08 | payment | MISS (gemini) | MISS | MISS |
| F09 | image-provider | MISS (gemini) | MISS | MISS |
| F11 | frontend | MISS (gemini) | MISS | MISS |
| F12 | recommendation | rank 3 (offline-heuristic) | MISS | rank 3 |

Not evaluated (no collected run):
F03, F10

- At least one AEGIS run did not produce a model result (fallback or no data); the AEGIS label is offline.
- Set GEMINI_PRICE_IN_PER_M and GEMINI_PRICE_OUT_PER_M to report cost; none is assumed.
- 2 of 12 catalogued faults have no collected run and were NOT evaluated.
