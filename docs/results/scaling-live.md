# Cost vs telemetry size (synthetic padding; shows cost behaviour, not accuracy)

| Items in | Items sent | ~Tokens if everything were sent | ~Tokens sent | Dropped | Merged | Mode | Real tokens in | Real tokens out | Latency ms | Retries | Top-1 (truth paymentservice) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 15 | 14 | 491 | 458 | 0 | 1 | gemini | 891 | 278 | 5938 | 2 | paymentservice |
| 150 | 120 | 5131 | 4098 | 29 | 1 | gemini | 7598 | 441 | 8531 | 0 | paymentservice |
| 1500 | 120 | 52206 | 4098 | 1374 | 6 | gemini | 7598 | 413 | 7844 | 0 | checkoutservice |
