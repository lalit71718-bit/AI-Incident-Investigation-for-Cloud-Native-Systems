# Three different platforms, broken on purpose

29 December 2026, one run on one computer. Real programs, a real database each, and only standard OpenTelemetry. AEGIS did not know the platforms, what was broken, or that a test was running. The right answers were [saved in Git](../../lab/platforms/run.py) before the run. Raw result: [`platform-test.json`](platform-test.json).

| Platform | Built with |
|---|---|
| FraudScope (the team's own project) | Node.js, MongoDB |
| Food orders: menu, orders, payment, and a card bank outside | Python, PostgreSQL |
| Train tickets: site, booking, mail | Node.js, Java, Python |

Fifteen copies ran at the same time, each as its own company: 36 minutes of normal work, 9 minutes broken, 10 minutes after the repair. About one request per second went to each.

## Result

- **Noticed: 9 of 11 faults.** Eight after 1 minute 46 seconds, the stopped backend after 5 minutes 48 seconds.
- **Right cause named: 6 of 11.**
- **No false alarm** in the 4 copies without a fault, also not with five times more visitors.

| Platform | What was broken | Noticed after | What AEGIS said | Right? |
|---|---|---|---|---|
| FraudScope | MongoDB cannot be reached | 1 min 46 s | MongoDB: database trouble | Yes |
| FraudScope | MongoDB 0.4 s slower | 1 min 46 s | MongoDB: database trouble, slow | Yes |
| FraudScope | The backend stops | 5 min 48 s | fraudscope-api stopped sending data | Right service, cause left open |
| FraudScope | Sign-in key changed, all users thrown out | not noticed | nothing | **Missed** |
| Food orders | A bug in payment | 1 min 46 s | payment: requests fail | Yes |
| Food orders | The card bank is slow | 1 min 46 s | payment: answers are slow | Yes |
| Food orders | PostgreSQL cannot be reached | 1 min 46 s | orders: requests fail | **Wrong part:** the service in front of the database |
| Food orders | 2 of 100 payments fail | not noticed | nothing | **Missed** |
| Train tickets | Booking stops | 1 min 46 s | site: requests fail | **Wrong part:** the service in front of booking |
| Train tickets | Booking 0.9 s slower | 1 min 46 s | booking: answers are slow | Yes |
| Train tickets | Mail fails, customers do not notice | 1 min 45 s | mail: requests fail | Yes |
| All three | Nothing broken (3 copies), five times more visitors (1 copy) | | nothing | Yes |

The table is the first try and stays as it was.

## After the improvements

After this test the detection learned to notice refused sign-ins and to name a service or database that its callers cannot reach. Then the **recorded data of the same run** was replayed through the new rules. The rules were written with this data in view, so this is **no blind test** and no new measurement of accuracy.

| | First try | Replay |
|---|---|---|
| Noticed | 9 of 11 | 10 of 11 (2 of 100 failing payments are still missed) |
| Right part named in the message | 7 of 11 | 10 of 11 |
| Cause also named, not left open | 6 of 11 | 8 of 11 (open: the stopped backend and the sign-in fault) |
| Message sent | after about 1 min 46 s, the stopped backend after 5 min 48 s | after 33 to 103 s, the sign-in fault after 2 min 47 s, the stopped backend after 3 min 40 s |
| False alarms in 4 copies without a fault | 0 | 0 |

The replay counts data as arrived 10 seconds after it happened. The investigation page was not changed: for booking and PostgreSQL it still names the service in front of them.

## Why the misses happened

- **Sign-in key:** the backend answers "please sign in" (401). AEGIS does not count answers 400 to 499 as failures, because wrong passwords and wrong addresses are normal.
- **2 of 100 payments:** below the limit of 5%.
- **PostgreSQL:** the Python library gives up before it writes a step for the database, so nothing in the data names it.
- **Booking:** the site reports only a failed call to an address. The detection does not know who answers there. The [live map](../MONITORING.md#the-live-map) does: it marked booking.

## The live map in the same test

The live map was written while this test ran and was read by hand during the 9 minutes, so it is **not** a blind test. It marked the right part in 7 of the 11 faults: the six above, with the card bank itself for the slow bank, and booking. For the stopped backend it said "no data now".

## Limits

- One run, small platforms, simple traffic. This does not show how AEGIS does on a large real system.
- All programs shared one computer with other work, and website builds and tests also ran during it.
- One of all requests with data was refused during the run, because too many arrived at once.
- FraudScope ran as a local copy. Its public website has no running backend.
- The incidents ended by themselves 6.5 minutes after the repair, the one of the stopped backend after 1.5 minutes.
- These numbers are separate from the [accuracy test with an AI model](README.md), where the right cause was among the first three answers in 3 of 10 faults.
