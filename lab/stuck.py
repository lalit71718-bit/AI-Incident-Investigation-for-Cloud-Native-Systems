"""Starts the shop so that a fault can last until its service is restarted, at most 30 minutes. Only for the remediation demo (compose.remediation.yaml).

The faults of faults.py live in the memory of a service and normally end after 120 seconds. A demo needs one that does not end by itself: only then a
recovery after a restart says something. Everything else is the shop as it is. Like faults.py, nothing here writes a log line."""
import faults

faults.MAX_SECONDS = 1800
faults.LIMITS["seconds"] = (1, faults.MAX_SECONDS)

from shop import app  # noqa: E402,F401  after the limit is set
