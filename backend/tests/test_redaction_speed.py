"""The text comes from outside. Hiding secrets must take time in proportion to its length, whatever is in it."""
import time

import pytest

from app import otlp
from app.core import redact

N = 200_000
PARTS = ["a", "1", "a@", "a.", "-", "_", " ", "'\"", "=", "a:", "://a:", "abc+.", "eyJ", "eyJ-", "eyJaaaaaaaaaa.", "password", "password=", "token ", "Bearer ", "postgres://", "sk_", "AKIA", "AIza", "ghp_", "aegis_it_",
         "-----BEGIN RSA PRIVATE KEY-----", "-----BEGIN ", "-----END RSA PRIVATE KEY-----"]


@pytest.mark.parametrize("part", PARTS)
def test_no_text_makes_it_slow(part):
    for text in (part * (N // len(part)), "a@" + part * (N // len(part)), "postgres://a:" + part * (N // len(part))):
        t = time.process_time()
        redact(text)
        assert time.process_time() - t < 1  # the earlier rules needed more than a minute for the worst of these


@pytest.mark.parametrize("text,hidden", [
    ("mail ana.b+c@example.co.uk now", "mail [REDACTED_EMAIL] now"),
    ("a@b", "a@b"), ("@example.com", "@example.com"),
    ("x@y.zz@z.de", "[REDACTED_EMAIL]@z.de"),
    ("postgresql+psycopg://me:s3cret@db:5432/x", "postgresql+psycopg://[REDACTED]@db:5432/x"),
    ("eyJhbGciOiJI.eyJzdWIiOiIx.SflKxwRJSMeK end", "[REDACTED_JWT] end"), ("eyJabc.def", "eyJabc.def"),
    ("a -----BEGIN RSA PRIVATE KEY-----\nMII\n-----END RSA PRIVATE KEY----- b", "a [REDACTED_PRIVATE_KEY] b"),
    ("a -----BEGIN PRIVATE KEY----- cut", "a [REDACTED_PRIVATE_KEY] cut"),
    ("password=hunter2222", "password=[REDACTED]"),
])
def test_what_is_hidden(text, hidden):
    assert redact(text) == hidden and redact(redact(text)) == hidden


def test_a_full_request_of_awkward_text_is_quick():
    data = {"resourceLogs": [{"resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "s"}}]}, "scopeLogs": [{"logRecords": [{"body": {"stringValue": "a" * 60_000 + str(i)}} for i in range(60)]}]}]}
    t = time.process_time()
    rows, _ = otlp.normalize_all("logs", data, {"org_id": "o", "environment": "production"}, otlp.datetime.now(otlp.timezone.utc))
    assert len(rows) == 60 and time.process_time() - t < 10
