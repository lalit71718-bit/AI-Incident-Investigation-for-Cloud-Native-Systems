# Which model produced these results?

The result files in this folder are kept exactly as they were written. This page only adds what is known about the model behind them.

| Files | Requested model | Served model |
|---|---|---|
| `eval-fixtures-smoke`, `eval-live-f04`, `eval-live-all`, `eval-live-round2` | `gemini-2.5-flash` | **Unknown: not recorded** |
| `scaling-live` | Not written in the file; `gemini-2.5-flash` was the default | **Unknown: not recorded** |
| F12 of `eval-live-round2`, AEGIS column | Not applicable: the Gemini call failed and the offline rules answered | Not applicable |

**F12 counts differently today.** In `eval-live-round2` the offline rules put the correct cause of F12 at rank 3 after the Gemini call had failed, and that was counted as an AEGIS hit. Under the rule of 25 December 2026 a failed model call is a miss, so the published top-3 of 3 of 10 contains 2 answers of the model and 1 of the offline rules. The published file is not changed.

"Model: gemini-2.5-flash" in those files is the model that was **asked for**. Google [announced](https://ai.google.dev/gemini-api/docs/deprecations) that requests for `gemini-2.5-flash` are routed to `gemini-3.5-flash-lite` from 1 December 2026, and these runs are from 10 to 13 December (UTC), so another model may have answered. No response was saved that would prove it either way, so these results are not relabelled and are not used as a "before" figure for `gemini-3.5-flash-lite`.

Investigations stored before this change have no `geminiCalls` record in their `context` field. That means "served model not recorded". They are not rewritten.
