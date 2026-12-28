# Gemini: a checked second opinion

The fixed rules name a suspected cause. Then a person can press **Ask Gemini**. Gemini judges the same saved evidence, without being told what the rules found. Plain code checks its answer and compares the two. A person decides.

| The answer agrees | It disagrees, and one item and one number are invented |
|---|---|
| ![A second opinion that agrees](screenshots/19-second-opinion.png) | ![A second opinion that disagrees, with warnings](screenshots/20-second-opinion-different.png) |

These pictures show the page with a **stand-in for tests**. The texts are written by us and are not answers of Gemini.

## Why this way

| Question | Answer |
|---|---|
| Why not let Gemini find the cause alone? | A model can invent. When only Gemini worked here, on pasted text, the true cause was in its top 3 for [3 of 10 faults](EVALUATION.md) |
| Why ask it at all? | It judges independently and explains in plain words, with doubts and a next step. When two different methods agree, a person can be more certain. When they do not, the person knows where to look |
| What if Gemini is down, or there is no key? | Nothing changes. The result of the rules, the approval and the repair never depend on it |

## The way of one question

```mermaid
flowchart LR
  S[(Saved evidence<br/>with checksum)] --> L[Measured values only<br/>at most 24,000 characters]
  L --> G[[Gemini<br/>gemini-3.5-flash-lite]]
  G --> C[Plain code checks<br/>items, services, numbers]
  C --> V[Compared with<br/>the fixed rules]
  V --> O[(Opinion<br/>cannot be changed)]
  O --> P{Person decides}
```

| Step | What happens |
|---|---|
| 1. Select | Requests, errors, times, calls, error lines, CPU, memory, reachability, missing data and new versions of a service (with the changed lines) become short lines with an id, for example `S14: payment-service \| DURING THE INCIDENT \| 152 requests in traces: 45 failed (29.6%)` |
| 2. Hold back | Gemini does **not** get the points, the suspected cause, where failures start, or the paths of failures. These are conclusions of the rules. It also gets no company, person, incident number or original record |
| 3. Limit | At most 24,000 characters, about 8,000 tokens. What is abnormal goes in first, and the page says how many lines were sent |
| 4. Ask | One request, medium thinking, JSON as the answer. Log texts are marked as data that is never an instruction |
| 5. Check | See the next table |
| 6. Save | One new row with the model that really answered, tokens, time, and checksums of the evidence and the question. The database refuses to change or delete it. The audit log gets an entry |

## What is checked

| Check | If it fails |
|---|---|
| Does every cited item exist in what was sent? | Shown as "Not in the evidence" |
| Does at least one item belong to the named service? | "No real evidence". The page says: do not use this opinion |
| Is the service in the evidence? | The same |
| Are times, percentages and counts such as "109 server errors" in the text also in the cited items? | "Check the numbers" |
| Has a doubt evidence? | "No evidence given" stands behind it |
| Does the answer have the agreed form? | It is thrown away, and this is recorded |

The checks prove that the evidence exists and belongs to the service. They do **not** prove that Gemini's reasoning is right.

## Gemini and the rules together

| Shown | Meaning |
|---|---|
| Same answer as the rules | Same services and same kinds of failure, or both name no cause for the same reason |
| Same service, other failure | For example "errors" and "memory" |
| Partly the same | One of several causes, or one more |
| Different from the rules | Look at both before you confirm |
| Only Gemini names a cause, Gemini names no cause, neither | As written |

If Gemini names another service, the button **Enter this cause myself** fills the correction form. Nothing is saved before a person presses Save.

## Limits and failures

| Case | What AEGIS does |
|---|---|
| HTTP 429 or a server error | At most 4 tries, waits as long as Google asks, and gives up after 75 seconds. The page says so |
| Wrong key, unknown model | One try, then a clear message |
| No key | The button is not there. The page says that the result does not need it |
| No telemetry stored | Gemini is not asked: it could only guess |
| Too many questions | 5 for each investigation, one at a time. A public server also has its [limits per minute and per day](DEPLOYMENT.md), and every repeated request counts |
| Who may ask | Everybody who may investigate. Auditors can read opinions |

**Data.** Secrets with known patterns are removed when telemetry arrives, again when it is read, and in Gemini's answer. On the free tier, Google may use what is sent to improve its products, so use only synthetic data there.

## The first real answer

On 28 December 2026 at 15:56 UTC, on a Mac with a real key: 109 failed requests in the test shop, model `gemini-3.5-flash-lite`, 6.7 seconds, 4,400 tokens in, 289 out and 1,407 for thinking. Gemini named the same cause as the rules, and all 11 cited items exist.

**One of its doubts was wrong:** "Payment-service counter reported 0 server errors". The counter had 109; 0 was the normal time before. At that time AEGIS did not check doubts, so nothing was marked. Since then a doubt needs evidence too, counts are checked, and the question names the time of every line in capitals. One example shows that it works, not how often it is right.

## How good is it?

**Not measured yet.** The automatic tests use a stand-in for Google's server, which says nothing about Gemini's quality. This measures it, on the same faults for Gemini, the rules and two simple baselines: [benchmark](../lab/benchmark/README.md#second-opinion-of-gemini-and-the-baselines).

## Where it is in the code

| File | Use |
|---|---|
| `backend/app/opinion.py` | What is sent, the checks, the comparison, saving |
| `backend/app/gemini.py` | The request, with limited retries |
| `backend/migrations/013_gemini_opinions.sql` | One new table. Nothing existing is changed. By hand back: `rollback/013_remove.sql` |
| `components/SecondOpinion.tsx` | The page |
| `backend/tests/test_opinion.py` | 71 tests |

This is not Stage 2.3 of the [roadmap](ROADMAP.md): Gemini does not search by itself and changes no result.
