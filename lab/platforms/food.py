"""Food orders, three services from one file: menu -> orders (PostgreSQL) -> payment -> a card bank outside. SERVICE chooses the service.
A new VERSION of the payment service brings a real mistake of a programmer. Nothing here is real: no money, no customers."""
import logging
import os

import psycopg
import requests
from flask import Flask, request

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
logging.getLogger("werkzeug").setLevel(logging.ERROR)
log, version, NEXT = logging.getLogger("food"), os.environ.get("VERSION", "1"), os.environ.get("NEXT_URL", "")


@app.post("/order")
def order():
    """menu: the page that the customer uses"""
    r = requests.post(NEXT + "/orders", json=request.json, timeout=6)
    return ("thank you", 200) if r.ok else ("please try again", 502)


@app.post("/orders")
def orders():
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=3) as c:
        n = c.execute("INSERT INTO orders (dish) VALUES (%s) RETURNING id", (request.json["dish"],)).fetchone()[0]
    r = requests.post(NEXT + "/pay", json={"order": n, "amount": 12}, timeout=5)
    if not r.ok:
        log.error("order %s was not paid, payment answered %s", n, r.status_code)
        return "not paid", 502
    log.info("order %s is ready", n)
    return "ok"


@app.post("/pay")
def pay():
    body = request.json
    amount = body["total"] if version == "2" else body["amount"]  # version 2 reads a name that the orders service does not send
    if version == "3" and body["order"] % 50 == 0:
        raise ValueError("amount could not be rounded")
    requests.get(NEXT + "/charge", params={"amount": amount}, timeout=5).raise_for_status()
    log.info("order %s paid", body["order"])
    return "paid"


app.run(host="127.0.0.1", port=int(os.environ["PORT"]), threaded=True)
