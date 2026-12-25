# Which model produced these results?

The result files in this folder are kept exactly as they were written. This page only adds what is known about the model behind them.

| Files | Requested model | Served model |
|---|---|---|
| `eval-fixtures-smoke`, `eval-live-f04`, `eval-live-all`, `eval-live-round2` | `gemini-2.5-flash` | **Unknown: not recorded** |
| `scaling-live` | Not written in the file; `gemini-2.5-flash` was the default | **Unknown: not recorded** |
| F12 of `eval-live-round2`, AEGIS column | Not applicable: the Gemini call failed and the offline rules answered | Not applicable |

"Model: gemini-2.5-flash" in those files is the model that was **asked for**. Google [announced](https://ai.google.dev/gemini-api/docs/deprecations) that requests for `gemini-2.5-flash` are routed to `gemini-3.5-flash-lite` from 1 December 2026, and these runs are from 10 to 13 December (UTC), so another model may have answered. No response was saved that would prove it either way, so these results are not relabelled and are not used as a "before" figure for `gemini-3.5-flash-lite`.

Investigations stored before this change have no `geminiCalls` record in their `context` field. That means "served model not recorded". They are not rewritten.
