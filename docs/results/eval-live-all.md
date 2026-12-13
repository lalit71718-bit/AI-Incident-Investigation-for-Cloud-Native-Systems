# AEGIS evaluation (2026-12-11T14:13:01.138034+00:00)

> **WITHDRAWN (13 December 2026): do not quote the real-fault accuracy figures below.** The test setup had broken the `product-catalog` service in most runs, so they measure that setup, not AEGIS. The current result is in [eval-live-round2.md](eval-live-round2.md).

Scope: collected. Scenarios scored: 10. Model: gemini-2.5-flash.

| Metric | Rule-based (no model) | Raw-log Gemini baseline | AEGIS |
|---|---|---|---|
| Top-1 | 0% | 10% | 10% |
| Top-3 | 10% | 10% | 20% |
| Citation validity (refs that exist and match) | not applicable | not applicable (no citations) | 100% (127/127) |
| Hypotheses fully verified | not applicable | not applicable | 30/30 |
| Model failures / retries | n/a | 0 | 0 / 5 |

| Fault | Truth | AEGIS (mode) | Raw-log baseline | Rule-based |
|---|---|---|---|---|
| F04 | payment | MISS (gemini) | MISS | MISS |
| F01 | ad | MISS (gemini) | MISS | MISS |
| F02 | ad | rank 2 (gemini) | MISS | rank 3 |
| F05 | product-catalog | rank 1 (gemini) | rank 1 | MISS |
| F06 | cart | MISS (gemini) | MISS | MISS |
| F07 | ad | MISS (gemini) | MISS | MISS |
| F08 | payment | MISS (gemini) | MISS | MISS |
| F09 | image-provider | MISS (gemini) | MISS | MISS |
| F11 | frontend | MISS (gemini) | MISS | MISS |
| F12 | recommendation | MISS (gemini) | MISS | MISS |

Not evaluated (no collected run):
F03, F10

- Set GEMINI_PRICE_IN_PER_M and GEMINI_PRICE_OUT_PER_M to report cost; none is assumed.
- 2 of 12 catalogued faults have no collected run and were NOT evaluated.
