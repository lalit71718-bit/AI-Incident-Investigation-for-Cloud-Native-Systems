# Three platforms, broken on purpose

`run.py` starts fifteen copies of three different platforms, breaks eleven of them and writes down what AEGIS says. The plan with the right answers is at the top of the file. Results: [`docs/results/platform-test.md`](../../docs/results/platform-test.md).

| File | What it is |
|---|---|
| `food.py` | Food orders: menu, orders, payment |
| `site.js`, `Booking.java`, `mail.py` | Train tickets |
| (not here) | FraudScope: a checkout of its backend with its packages installed |

It needs a local AEGIS, MongoDB on port 27117, PostgreSQL on port 5533 (its password in `PLATFORM_TEST_PGPASSWORD`), and the OpenTelemetry packages for Node.js, Python and Java. `python run.py --help` lists the folders to give. It makes its own test companies, so never point it at the live site. With the normal times it takes 55 minutes.
