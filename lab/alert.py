"""The alert rule of the test shop. It watches one number that customers feel: how many orders fail. Standard library only.

    AEGIS_CONNECTION_KEY=<key> python lab/alert.py

The same rule for Prometheus, which most companies use, would be:

    expr: sum(rate(http_requests_total{route="/orders",status_code=~"5.."}[1m])) / sum(rate(http_requests_total{route="/orders"}[1m])) > 0.05
    for: 30s

It sends the message in the format of the Prometheus Alertmanager to the alert webhook of AEGIS. AEGIS opens an incident; it does not start an
investigation by itself. The message says only what customers feel. It names no cause, because the rule does not know it."""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

SHOP, AEGIS = os.environ.get("SHOP_URL", "http://127.0.0.1:8088").rstrip("/"), os.environ.get("AEGIS_URL", "http://127.0.0.1:8000").rstrip("/")
LIMIT, WINDOW_S, FOR_S, EVERY_S, ENOUGH = 0.05, 60, 30, 5, 20  # more than 5% of at least 20 orders in a minute, for 30 seconds
LINE = re.compile(r'^http_requests_total\{([^}]*)\} (\S+)$', re.M)
web = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def count(text: str) -> tuple[float, float]:
    """All orders and the failed ones since the gateway started, from its Prometheus page."""
    total = failed = 0.0
    for labels, value in LINE.findall(text):
        if 'route="/orders"' in labels:
            total += float(value)
            failed += float(value) if 'status_code="5' in labels else 0
    return total, failed


class Rule:
    """Keeps the readings of the last minute. `step` returns "firing" once per alert, "resolved" when it is over, otherwise None."""

    def __init__(self):
        self.readings, self.since, self.firing, self.share = [], None, False, 0.0

    def step(self, at: float, total: float, failed: float) -> str | None:
        if self.readings and total < self.readings[-1][1]:  # the gateway started again and counts from zero
            self.readings = []
        self.readings = [r for r in self.readings if at - r[0] <= WINDOW_S] + [(at, total, failed)]
        first = self.readings[0]
        orders, bad = total - first[1], failed - first[2]
        self.share = bad / orders if orders else 0.0
        if orders >= ENOUGH and self.share > LIMIT:
            self.since = self.since or at
            if not self.firing and at - self.since >= FOR_S:
                self.firing = True
                return "firing"
        elif orders >= ENOUGH:
            was, self.since, self.firing = self.firing, None, False
            return "resolved" if was else None
        return None


def message(rule: Rule) -> dict:
    start = datetime.fromtimestamp(rule.since, timezone.utc).isoformat(timespec="seconds")
    labels = {"alertname": "Customers cannot order", "service": "api-gateway", "severity": "critical"}
    return {"version": "4", "status": "firing", "groupKey": "shop/orders", "commonLabels": labels,
            "alerts": [{"status": "firing", "labels": labels, "startsAt": start, "annotations": {"summary": f"{100 * rule.share:.0f}% of the orders of the last minute failed (limit {100 * LIMIT:.0f}% for {FOR_S} seconds)"}}]}


def send(what: dict) -> dict:
    ask = urllib.request.Request(f"{AEGIS}/api/webhooks/alertmanager", json.dumps(what).encode(), {"content-type": "application/json", "authorization": f"Bearer {os.environ['AEGIS_CONNECTION_KEY']}"})
    with web.open(ask, timeout=15) as r:
        return json.load(r)


def say(text: str) -> None:
    print(f"{time.strftime('%H:%M:%S')}  [alert rule]  {text}", flush=True)


def main() -> None:
    if not os.environ.get("AEGIS_CONNECTION_KEY"):
        sys.exit("AEGIS_CONNECTION_KEY is missing.")
    rule, waiting = Rule(), None
    say(f"watching {SHOP}: alert when more than {100 * LIMIT:.0f}% of the orders of a minute fail, for {FOR_S} seconds")
    while True:
        try:
            with web.open(f"{SHOP}/metrics", timeout=5) as r:
                event = rule.step(time.time(), *count(r.read().decode()))
        except OSError:  # the shop is not running, or it restarts
            event = None
        if event == "firing":
            waiting = message(rule)
        elif event == "resolved":
            say(f"over: {100 * rule.share:.0f}% of the orders of the last minute failed")
        if waiting:
            try:
                answer = send(waiting)
                say(f"ALERT: {waiting['alerts'][0]['annotations']['summary']}. AEGIS opened the incident {answer['incidentId']}")
                waiting = None
            except urllib.error.HTTPError as e:
                say(f"AEGIS refused the alert: {e.code}")
                waiting = None
            except OSError:
                say("AEGIS does not answer. The alert is sent again")
        time.sleep(EVERY_S)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
