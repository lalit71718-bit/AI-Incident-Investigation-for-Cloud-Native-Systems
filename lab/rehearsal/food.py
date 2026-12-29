"""The food shop of lab/platforms/food.py for the failure rehearsal. With FULL=1 it also records what the rehearsal recommends:
the name of the called service in every call, and connecting to the database as a step of its own. No money and no customers are real."""
import os
import runpy
from pathlib import Path

import psycopg
from opentelemetry import trace
from opentelemetry.sdk.trace import SpanProcessor
from opentelemetry.trace import SpanKind


class NameTheService(SpanProcessor):
    def on_start(self, span, parent_context=None):
        if span.kind == SpanKind.CLIENT and os.environ.get("NEXT_NAME") and "http.method" in (span.attributes or {}):
            span.set_attribute("peer.service", os.environ["NEXT_NAME"])


if os.environ.get("FULL") == "1":
    trace.get_tracer_provider().add_span_processor(NameTheService())
    plain, tracer = psycopg.connect, trace.get_tracer("food")

    def connect(*a, **k):
        with tracer.start_as_current_span("connect", kind=SpanKind.CLIENT, attributes={"db.system": "postgresql"}):
            return plain(*a, **k)

    psycopg.connect = connect
runpy.run_path(str(Path(__file__).resolve().parents[1] / "platforms" / "food.py"), run_name="__main__")
