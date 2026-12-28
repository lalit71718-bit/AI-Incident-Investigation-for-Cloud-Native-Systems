"""Sends normal orders to the test shop until you press Ctrl+C: about two a second. Of 20 customers, 8 pay with UPI, 9 by card and 3 in cash. Standard library only.

    python3 harness/demo/orders.py

AEGIS compares an incident with the time before it, so start this about 25 minutes before the fault. A few orders fail on purpose, as in
real life: every 40th item does not exist (404) and every 50th card is declined (402). Both are normal and not a fault of the shop."""
import json
import os
import time
import urllib.error
import urllib.request

URL = os.environ.get("SHOP_URL", "http://localhost:8088").rstrip("/") + "/orders"
BANKS = ("card:hdfc", "card:sbi", "card:icici", "card:axis")
web = urllib.request.build_opener(urllib.request.ProxyHandler({}))
began, n, answers = time.time(), 0, {}
print(f"Sending orders to {URL}. Stop with Ctrl+C.", flush=True)
try:
    while True:
        n += 1
        order = {"item": "unicorn" if n % 40 == 0 else "pen" if n % 3 == 0 else "book", "card": "declined" if n % 50 == 0 else "upi" if n % 20 < 17 and n % 2 else BANKS[n // 2 % 4] if n % 20 < 17 else "cod"}
        try:
            with web.open(urllib.request.Request(URL, json.dumps(order).encode(), {"content-type": "application/json"}), timeout=10) as r:
                answer = r.status
        except urllib.error.HTTPError as e:
            answer = e.code
        except OSError:  # the shop is not running, or it restarts
            answer = "no answer"
        answers[answer] = answers.get(answer, 0) + 1
        if n % 60 == 0:
            minutes = (time.time() - began) / 60
            print(f"{time.strftime('%H:%M:%S')}  {minutes:4.1f} minutes, {n} orders, answers {answers}{'  READY for the fault' if minutes >= 25 else ''}", flush=True)
        time.sleep(0.5)
except KeyboardInterrupt:
    print(f"\nStopped after {n} orders: {answers}")
