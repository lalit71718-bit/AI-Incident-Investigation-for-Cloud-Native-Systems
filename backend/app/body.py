"""Reads the JSON body of a request. Every address that takes JSON from people or from the alert webhook uses this one check, so that nothing malformed gets
as far as the program or the database. A refusal is always a 400 that repeats nothing of what was sent. The size is limited before this, in main.py (413)."""
from __future__ import annotations

from fastapi import Request

from .tenancy import AccessError

MAX_DEPTH = 32  # objects and lists inside each other; the deepest real request, an alert notification, needs 4


def refused(message: str) -> AccessError:
    return AccessError(400, message, "invalid")


def storable(text: str) -> bool:
    """PostgreSQL cannot store a zero character, and half a character (a lone surrogate) cannot be written as UTF-8."""
    if "\x00" in text:
        return False
    try:
        text.encode()
    except UnicodeEncodeError:
        return False
    return True


def check(value) -> None:
    """Without recursion, so that the check itself cannot run out of stack."""
    level, depth = [value], 0
    while level:
        below = []
        for v in level:
            if isinstance(v, str):
                if not storable(v):
                    raise refused("The text has characters that cannot be stored. Please type it again.")
            elif isinstance(v, dict):
                below += v.keys()
                below += v.values()
            elif isinstance(v, list):
                below += v
        if any(isinstance(v, (dict, list)) for v in level):
            depth += 1
            if depth > MAX_DEPTH:
                raise refused("The data is nested too deeply.")
        level = below


async def parse(request: Request):
    """Any JSON value, already checked."""
    try:
        value = await request.json()
    except RecursionError:
        raise refused("The data is nested too deeply.") from None
    except ValueError:  # no JSON, no UTF-8, or a number with thousands of digits
        raise refused("invalid JSON") from None
    check(value)
    return value


async def read(request: Request) -> dict:
    """The usual case: the body must be an object."""
    value = await parse(request)
    if not isinstance(value, dict):
        raise refused("invalid JSON")
    return value
