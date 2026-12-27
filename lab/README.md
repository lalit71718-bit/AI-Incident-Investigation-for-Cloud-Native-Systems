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
