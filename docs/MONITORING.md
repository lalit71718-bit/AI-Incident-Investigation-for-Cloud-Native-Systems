# Live checks and alerts

AEGIS opens the public addresses of a company as a visitor would. When one stops answering it opens an incident, takes a first look with fixed rules (no AI model) and tells the team. No code, password or Git account is needed.

## Live checks

- Every address is opened once a minute. A status below 400 within 10 seconds is a good answer; redirects are not followed and the page itself is not read.
- Three failures in a row open one critical incident. Two good answers in a row end the trouble. If it fails again within an hour, the same incident is used and nobody is alarmed again.
- Before an incident is opened, AEGIS checks its own connection, so that a fault of AEGIS alarms nobody.
- At most 5 addresses per company and 200 in all. Ports 80 and 443 only, IPv4 only.
- An address must be public. It is resolved for every check and the connection goes to exactly the address that was checked, so it cannot be used to reach a private network.

## Alerts

- Sent for critical and high incidents, whether a live check, a person or Alertmanager reported them.
- **Email:** owners, admins, managers and SREs, at most 20 people per incident. The company can switch emails off; each person can stop their own. At most `AEGIS_ALERT_MAIL_PER_DAY` (150) for all companies, counted since the server started.
- **Slack:** one channel per company, made by its owner or admin and connected on the Monitoring page through an incoming webhook. A company's incidents go only to its own channel. AEGIS can post there and read nothing. The address is a secret: it is never returned or logged, but it is stored in the database without encryption of its own.
- **I'm on it** in the Workbench shows who works on an incident, and tells Slack once.
- An alert that fails is not sent again. The reason is in the server log.

## Limits

- **While the server sleeps nothing is checked.** A free Render server sleeps when nobody uses it. For real monitoring it must always be on. The page shows the time of the last check.
- One server and one place: a fault that only some visitors see is not noticed, and a check that needs a login is not possible.
- A page that answers but is wrong inside counts as working. A health address that tests the database and other parts sees more.
- A live check shows *that* something is broken. The cause needs [telemetry](TELEMETRY.md).
- Two running servers would both check. The database lets only one of them open the incident.
