# Architecture in diagrams

The short overview is in the [main README](../README.md#architecture). This page shows the same system from four sides.

## The way of an incident

At the two diamonds AEGIS waits for a person. The dotted way is optional: without Gemini everything else works the same ([how it works](GEMINI_SECOND_OPINION.md)).

```mermaid
flowchart LR
  T[Logs, metrics, traces<br/>OpenTelemetry Collector] --> S[(Stored per company)]
  R[Person or<br/>alert webhook] --> I[Incident]
  S --> X[Fixed rules<br/>abnormal signals, calls, scoring]
  I --> X
  X --> E[Suspected cause, impact, timeline<br/>saved with a checksum]
  E --> H{Person confirms,<br/>corrects or rejects}
  E -.->|on request, measured values only| M[[Gemini<br/>second opinion]]
  M -.->|cited items checked by code| H
  H --> P[Recommendation<br/>1 of 4 allowed actions]
  P --> Q{Person approves<br/>or rejects}
  Q --> D[Dry run, then restart,<br/>or a release taken back<br/>test shop only]
  D --> V[Recovery check<br/>with new telemetry]
  V --> O[Report]
```

Pasted text goes the older way of Stage 1, with Gemini or offline rules:

```mermaid
flowchart LR
  A[Alerts + telemetry<br/>logs, metrics, traces] --> B[Bounded fetch<br/>+ redaction]
  B --> C[Context control<br/>merge, truncate, rank]
  C --> D[Gemini 3.5 Flash-Lite<br/>single prompt or ADK agent]
  D --> E[Evidence audit<br/>plain-code citation check]
  E --> F[Ranked hypotheses<br/>with confidence]
  F --> G{Human gate<br/>confirm / correct / reject}
  G --> H[Approve or block<br/>dry-run action only]
  H --> I[Recovery check<br/>before vs after]
  G -.-> J[(Append-only audit log)]
  H -.-> J
  D -.-> K[Offline rules fallback<br/>labelled, no model]
```

## The parts and where they run

The test shop and its agent run only on the computer that shows the demo. A public server never executes anything.

```mermaid
flowchart TB
  U([On-call engineer]) --> W
  subgraph Web[Vercel]
    W[Next.js app<br/>landing, login, dashboard, workbench]
  end
  subgraph API[Render]
    F[FastAPI service<br/>login, companies, roles]
    N[Telemetry intake and<br/>rule-based investigation]
    M[Remediation<br/>approval, action, recovery]
    V[Redaction, context control,<br/>citation verifier, approval gate]
    SO[Second opinion<br/>checks and comparison]
    A[Google ADK agent<br/>4 read-only tools]
  end
  subgraph Shop[Only on the computer that runs the demo]
    K[OpenTelemetry Collector]
    G2[Shop agent] --> TS[Test shop<br/>four services] --> K
  end
  DB[(PostgreSQL<br/>Neon / local Docker)]
  G[[Gemini 3.5 Flash-Lite]]
  W -->|HTTPS| F
  F --> N
  F --> M
  F --> V
  F --> A
  F --> DB
  K -->|OTLP + connection key| N
  M -->|restart, or take a release back| G2
  N -->|saved evidence| SO --> G
  V --> G
  A --> G
  subgraph Lab[Team laptop]
    O[OpenTelemetry Demo<br/>microservices] --> H[Fault harness<br/>inject, collect, reset]
    O --> P[Prometheus / Jaeger / logs] --> H
  end
  H -->|incident files| F
```

## The data

Every record of a company carries the company. The database refuses records that mix two companies.

```mermaid
erDiagram
  organizations ||--o{ memberships : has
  users ||--o{ memberships : "has a role in"
  organizations ||--o{ incidents : owns
  organizations ||--o{ telemetry_connections : owns
  telemetry_connections ||--o{ telemetry_records : receives
  investigations ||--o| investigation_snapshots : "saves its evidence in"
  investigations ||--o{ gemini_opinions : "second opinion"
  incidents ||--o{ incident_links : "is related by"
  incidents ||--o{ telemetry_items : has
  incidents ||--o{ investigations : "investigated by"
  incidents ||--o{ decisions : receives
  investigations ||--o{ decisions : "decided on"
  investigations ||--o{ remediation_requests : "recommends for"
  remediation_requests ||--o{ remediation_runs : "dry run or execution"
  remediation_runs ||--o{ remediation_verifications : "recovery check"
  incidents ||--o{ audit_log : records
  users ||--o{ sessions : opens
  eval_runs
```

## How the Gemini path was evaluated

```mermaid
flowchart LR
  I[Inject one known fault] --> C[Collect bounded telemetry<br/>+ no-fault control window] --> R[Same redacted input]
  R --> S1[AEGIS]
  R --> S2[Raw-log Gemini baseline]
  R --> S3[Rule-based baseline]
  S1 & S2 & S3 --> M[Top-1 / top-3, time,<br/>tokens, citation validity]
  GT[(Ground truth<br/>hidden from analyzers)] --> M
```

Method and results: [EVALUATION.md](EVALUATION.md). The rule-based investigation has its own [benchmark](../lab/benchmark/README.md).
