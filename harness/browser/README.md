# Browser check of the Workbench

Opens the Workbench in a real browser, with the real servers and a real PostgreSQL database. All telemetry in it is synthetic. Use a **new, empty test database** on your own computer, never staging or production; `seed.py` stops if it finds users.

| File | Use |
|---|---|
| `seed.py` | Two companies, six roles, ten incidents, through the API |
| `check.mjs` | The checks. Needs Playwright with Chromium; it is not a dependency of AEGIS |
| `api_stand_in.py` | The API with a stand-in for Gemini, for the part `opinion`. No key, and no request leaves the computer |
| `webkit.py` | The pages, one investigation and the report form in WebKit, the engine of the iPhone, at 390, 320 and 820 pixels. Needs Linux |
| `fill.py` | Fills the storage of the test company Rival Ltd with real runs, for the warnings at 80% and 95% and the full state |

```bash
npx next build
```

```bash
AEGIS_REQUIRE_AUTH=1 AEGIS_TELEMETRY_MAX_RECORDS=1000000 AEGIS_TELEMETRY_MAX_MB=2000 AEGIS_TELEMETRY_TOTAL_MB=4000 AEGIS_SNAPSHOT_MAX_MB=8 DATABASE_URL=$TEST_DB python -m uvicorn app.main:app --app-dir backend --port 8000
```

```bash
AEGIS_BACKEND_URL=http://127.0.0.1:8000 BACKEND_URL=http://127.0.0.1:8000 npx next start -p 3000
```

```bash
python harness/browser/seed.py $TEST_DB http://127.0.0.1:8000 http://127.0.0.1:3000 seed.json && node harness/browser/check.mjs http://127.0.0.1:3000 seed.json shots roles data phone pages flow decisions remediation
```

```bash
python harness/browser/fill.py $TEST_DB http://127.0.0.1:8000 http://127.0.0.1:3000 seed.json notice && WANT=notice node harness/browser/check.mjs http://127.0.0.1:3000 seed.json shots storage
```

The story of the demo with the real shop, a release and its way back (needs a running demo and 25 minutes of orders): `node harness/browser/story.mjs http://localhost:3000 shots`.

For the second opinion, start `python harness/browser/api_stand_in.py 8000` instead of the backend, with the same settings and a new database, run `seed.py`, and then the part `opinion`.

The last command again with `strong-warning` and `WANT=strong`, then with `full` and `WANT=full`. `seed.json` holds sessions of the test users: do not commit it.

`next build` must run with the two backend addresses of `next start`, and with an internet connection: it downloads the fonts from Google. Three states are made by changing the server's answer on its way to the page, and the check says so in its output: late or expired data, a wrong checksum, and a record that was deleted meanwhile. The backend tests cover the real cases.
