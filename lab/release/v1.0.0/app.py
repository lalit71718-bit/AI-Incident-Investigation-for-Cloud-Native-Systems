"""The payment service: the frame of the test shop (logs, metrics, traces) around the rules in payment.py."""
import contextlib

with contextlib.suppress(ImportError):  # only there with compose.remediation.yaml: lets an injected fault last longer
    import stuck  # noqa: F401

from fastapi import HTTPException

import payment
from shop import app, log

app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != "/charge"]


@app.post("/charge")
def charge(body: dict):
    method = str(body.get("card") or "")
    try:
        return payment.charge(method, 499.0)
    except payment.Declined:
        log.warning("payment declined")
        raise HTTPException(402, "payment declined") from None
    except Exception as e:
        log.critical("payment failed for method %s: %s: %s", method.split(":")[0], type(e).__name__, e, exc_info=True)
        raise
