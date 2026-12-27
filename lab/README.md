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
