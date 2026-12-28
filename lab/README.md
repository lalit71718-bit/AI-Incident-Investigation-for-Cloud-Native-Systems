# Test shop

Four small services that send real telemetry to AEGIS, for testing only. Orders and faults are invented, so the data is **synthetic**.

`api-gateway` → `order-service` → `inventory-service` (PostgreSQL) and `payment-service`, plus an OpenTelemetry Collector and Jaeger.

## Run it

Needs Docker and a running AEGIS API with its database.

1. In AEGIS: Telemetry → Connections → New connection. Environment `lab`, kind of data "Synthetic demonstration".
2. Start the shop with the key:

```bash
AEGIS_CONNECTION_KEY=<key> docker compose -f lab/compose.yaml up -d --build --wait
```

3. Send orders and check what arrived (standard Python, no packages):

```bash
AEGIS_EMAIL=<email> AEGIS_PASSWORD=<password> python lab/check.py
```

4. Stop it:

```bash
docker compose -f lab/compose.yaml down -v
```

| Address | What |
|---|---|
| `http://localhost:8088/orders` | the shop, for example `{"item": "book", "card": "ok"}` |
| `http://localhost:16686` | Jaeger |

| `card` or `item` | Result |
|---|---|
| card `ok` / `slow` | 200, fast / slow payment |
| card `declined` | 402 and a warning |
| any other card | the payment service crashes: critical log with exception, 502 |
| unknown item | 404 |

Settings: `AEGIS_OTLP_ENDPOINT` (default `http://host.docker.internal:8000/api/otlp`), `LAB_ENVIRONMENT` (default `lab`), and for the check `AEGIS_URL`, `SHOP_URL`, `JAEGER_URL`.

## Inject a known fault

For testing investigations. The normal start above has no fault switches. Start the shop with a second file instead:

```bash
AEGIS_CONNECTION_KEY=<key> docker compose -f lab/compose.yaml -f lab/compose.faults.yaml up -d --build --wait
```

Then inject one fault. The script waits until it is over:

```bash
python lab/fault.py errors payment-service --share 0.5 --seconds 60
```

| Fault | What happens | Where |
|---|---|---|
| `slow` | A share of the requests takes longer (`--share`, `--ms`) | any service |
| `errors` | A share of the requests fails with an exception (`--share`) | any service |
| `cpu` | Calculates in a loop, up to the limit of half a core | any service |
| `memory` | Memory filled up to 90% of the limit of 256 MB | any service |
| `down` | Container stopped, then started again | any service |
| `db-down` | Database paused, then resumed | database of inventory-service |
| `db-busy` | Other queries use all 5 database connections (`--ms` each) | database of inventory-service |
| `two` | `payment-service` fails, and separately the stock question at `inventory-service` is slow | both |

Rules:

- Every fault ends by itself after at most 120 seconds, also when the script is closed.
- The switch listens inside the container only. The script knows this fixed list, chooses only shop containers, and accepts no commands.
- The real start and end go to `lab/truth.jsonl`. AEGIS never receives that file, and no log line or span names the fault.
- With this start, each service is limited to half a core, a database call is given up after 2 seconds, and `POST /stock` asks for the stock without `order-service`.

Check all faults against the telemetry stored in AEGIS (about 6 minutes, or name single faults):

```bash
AEGIS_EMAIL=<email> AEGIS_PASSWORD=<password> python lab/check_faults.py
```

After a fault that stops a container, "Nothing was refused" in `lab/check.py` fails for this company: the collector marks the end of the stopped metrics with empty records, and AEGIS counts them as refused (`no_recorded_value`). Nothing is lost.

The benchmark scenarios are in [benchmark/README.md](benchmark/README.md).

## The release story

A bad release, an alert, the cause, and the way back through Git and the pipeline: [docs/RELEASE_STORY.md](../docs/RELEASE_STORY.md). `harness/demo/demo.sh` runs all of it.

| File | What |
|---|---|
| `release/` | Version 1.0.0 of the payment service, and what version 1.1.0 changes |
| `pipeline.py` | The Git repository, test, build, deploy, the message to AEGIS, and taking a commit back |
| `compose.release.yaml` | The payment service from the image that the pipeline built |
| `alert.py` | The alert rule: more than 5% of the orders fail for 30 seconds |
| `compare.py` | The newest incident beside the truth and two simple guesses |

## Remediation demo

From a fault to a checked recovery, with a real restart in the test shop. How it works: [docs/STAGE_3_REMEDIATION.md](../docs/STAGE_3_REMEDIATION.md).

`lab/remediation_demo.py` needs `httpx`; use the Python of the backend. The commands are for bash (on Windows: Git Bash). Start AEGIS with login and a **test database**.

1. Start the backend and create the test company. This writes `lab/.env.remediation` with the settings and two test logins; git ignores it.

```bash
AEGIS_REQUIRE_AUTH=1 python -m uvicorn app.main:app --app-dir backend --port 8000
```

```bash
python lab/remediation_demo.py setup
```

2. Stop the backend and start it again **with these settings and more storage**, then the agent and the shop, each in its own window:

```bash
set -a; . lab/.env.remediation; set +a
AEGIS_TELEMETRY_MAX_MB=1000 AEGIS_TELEMETRY_TOTAL_MB=2000 AEGIS_TELEMETRY_MAX_RECORDS=1000000 AEGIS_REQUIRE_AUTH=1 python -m uvicorn app.main:app --app-dir backend --port 8000
```

```bash
set -a; . lab/.env.remediation; set +a; python lab/control.py
```

```bash
set -a; . lab/.env.remediation; set +a; docker compose -f lab/compose.yaml -f lab/compose.faults.yaml -f lab/compose.remediation.yaml up -d --build --wait
```

3. Send normal orders, and leave this running. Wait **25 minutes**: AEGIS needs to know what is normal.

```bash
python lab/remediation_demo.py orders
```

4. Run the demo, about 13 minutes:

```bash
python lab/remediation_demo.py run
```

Expected: Recovered. Wait 25 minutes between two runs. The other results:

| Command | What happens after the restart | Expected |
|---|---|---|
| `run --scenario partly` | The fault returns with a third of the failures | Partially recovered |
| `run --scenario not-recovered` | The fault returns as it was, as with a broken release | Not recovered |
| `run --scenario insufficient` | The collector stops, so no telemetry arrives | Insufficient evidence |

**By hand in the browser:** `python lab/remediation_demo.py fault`, wait 6 minutes, sign in with a login from `lab/.env.remediation`, report the incident with environment `lab` and synthetic data, and follow the section "Remediation". With Playwright, `harness/browser/live.mjs` does the same.

- The fault lasts until the service is restarted, at most 30 minutes. `python lab/remediation_demo.py fault --clear` ends it.
- **Storage:** the orders fill about 2.6 MB and 1,200 records per minute (measured on 28 December 2026). The normal limit of 100 MB per company would be reached after about 38 minutes, at the end of the first run. AEGIS then refuses new telemetry, and the recovery check would lack data. That is why step 2 raises the limits.
- On Linux without Docker Desktop, add `--host 0.0.0.0` to the backend so that the shop can reach it.
