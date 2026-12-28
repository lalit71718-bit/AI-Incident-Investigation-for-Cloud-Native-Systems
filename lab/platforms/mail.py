"""Sends the ticket (it only pretends to). Version 2 was built without its template file."""
import logging
import os

from flask import Flask

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
logging.getLogger("werkzeug").setLevel(logging.ERROR)


@app.post("/mail")
def mail():
    if os.environ.get("VERSION") == "2":
        open("/templates/ticket.html").read()
    logging.getLogger("mail").info("ticket sent")
    return "sent"


app.run(host="127.0.0.1", port=int(os.environ["PORT"]), threaded=True)
