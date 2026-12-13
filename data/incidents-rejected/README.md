# Set-aside runs

A run is set aside only when the quality check shows the fault never appeared in the telemetry because of a problem in the test setup, never because AEGIS got it wrong. Each is listed here with its reason.

| File | Fault | Reason |
|---|---|---|
| run-f04-* (earlier set-aside run) | F04 | No payment signal in the collected window; re-run produced the scored F04 incident. |
| run-f01-20261211104754.json | F01 | The telemetry collector was crash-looping (Docker engine too slow for its docker_stats receiver), so the `ad` service sent no telemetry at all (0 of 90 items). Fixed by removing that receiver from the local demo config; re-run after the fix. |
| run-f03-20261211130443.json | F03 | Not evaluated. F03 is a memory leak in `email`; the collector gathers latency, error-rate, span and log items but no memory metrics (the only memory source, the container stats receiver, was removed to stop collector crashes), and `email` produced no telemetry in the window. The signal this fault produces was not observable with the collector as built, so scoring it would not be fair to either system. Listed as not evaluated. |

Selection rule used for all runs: a run is set aside only when the true service sent no telemetry at all or the fault's own signal cannot be observed by the collector. Runs where the service is present but quiet (F06, F09) are kept and scored, because they are real hard cases.

## Round 2 (with control window), 2026-12-12: set aside before any scoring

| File | Fault | Reason |
|---|---|---|
| run-f01-20261212071041.json | F01 | The PC slept during the run: about 2 hours passed between the control window and collection. |
| run-f02-20261212091628.json | F02 | PC standby during the control window: no service got a control value. |
| run-f04-20261212120627.json | F04 | The PC slept during the run: about 3 hours between control window and collection; `payment` absent. |

The runner now discards a run by itself if its waits take much longer than planned.
