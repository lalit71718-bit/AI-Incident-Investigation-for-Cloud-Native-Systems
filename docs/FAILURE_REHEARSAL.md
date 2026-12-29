# Failure rehearsal

**The question:** if a service fails tomorrow, will the team be able to find the cause with the data it collects today?

The page **Rehearsal** answers it before the failure happens. AEGIS copies the normal telemetry of a company, adds a pretend failure to the copy, and runs its normal investigation on it. It does this for every service and three kinds of failure: errors, slow, stopped. The result is a grid:

| Box | Meaning |
|---|---|
| Cause found | AEGIS would name the right service, and only that one |
| Cannot tell | AEGIS would name no cause, or several |
| Wrong service | AEGIS would blame another service |

For a box that is not green, AEGIS adds data that may be missing to the copy and investigates again. Only an addition that turned the answer right is recommended: the name of the called service in every call, traces of a silent service, connecting to the database as a step of its own. A health reading is recommended as "helps a little" when it only shows a sign.

## How it works

1. `backend/app/rehearsal.py` opens one database transaction and makes temporary tables with the names of the real ones. The investigation reads those. The transaction is always taken back: no stored record, incident, limit or setting changes, and there is no migration.
2. `backend/app/rehearsal_model.py` changes the copy. It learns from the normal data who calls whom. A failing service makes its callers fail, a slow one makes them wait, a stopped one sends nothing any more.
3. The rules of the investigation are the same as for a real incident, with the same numbers. No AI model is asked.

Nothing is broken in the system of the company. A rehearsal needs 30 minutes of normal traces; if the newest ones show trouble, it says so and stops.

## The dummy data

`backend/app/rehearsal_demo/` holds 13 recordings of a small food shop (menu, orders, payment, PostgreSQL), each 15 minutes normal and 4 minutes broken. The programs, their requests and their telemetry are real; the orders are invented, and no customer or money is. `lab/rehearsal/record.py` records them, and `export.py` turns a recording into a file.

- **With missing data:** calls carry only an address, and nobody asks the services whether they are alive.
- **With the data added:** the same shop after following the recommendations.

Both were really broken: a programming mistake, a slow bank, a killed program, a cut database connection.

## Results of 29 December 2026

| Shop | Predictions compared with a real failure | The same |
|---|---|---|
| With missing data, first version of the calculation | 5 (and 3 where payment sends nothing) | 7 of 8 |
| With missing data, today | 5 | 5 of 5 |
| With the data added | 6 | 6 of 6 |

How to read this:

- "The same" means: AEGIS named the same service (or none) as predicted, **also when that answer is wrong**. A rehearsal is right when it knows where AEGIS will fail.
- The first version missed one: the cut database. Most database libraries record a query but not a connection, so a refused connection leaves no trace. The calculation was corrected with this recording, so the "5 of 5" is not an independent result.
- The 6 of 6 is: the predictions were made and saved before the failures of that shop were read, and nothing was changed afterwards.
- With missing data, AEGIS really blamed the wrong service when orders, payment or the database stopped. With the recommended data it really named all three.
- When the menu stops, AEGIS names no cause in any case: nobody inside the shop calls it, so there is no failed request. The live check on the page Monitoring is the right tool for that.

## Limits

- One small shop. Nobody has measured how good the predictions are for a large system.
- A pretend failure is simpler than a real one: there are no retries, queues that fill up, or partial failures. A green box means that the data is good enough for this kind of failure. It is not a promise.
- The newest result of each company is kept in memory, until the server restarts.
- At most 8 services and databases, the busiest first, and 40,000 records in five minutes.
- Other tools break real systems on purpose, replay incidents to score agents, or check whether data is there. In our search we found no product that does all steps shown here. This is not a proof that none exists.
