"""The five faults that engineers must hear about at once, and what the message says: what happened, why (probably), what to check first, and who takes it.

website down | backend stopped | server errors | database down | sign-in fails for many users

Plain code, no AI model. The reason is read from the errors that the platform itself reported. It is a hint for a person and never a proof, so the
message says "probably" and asks. Texts from the platform were redacted when they arrived, and alerts.py redacts once more."""
from __future__ import annotations

import re

from .intelligence.facts import UNREACHABLE

ASK = "Nobody has taken this yet. Do you want to fix it yourself, or should AEGIS suggest a repair?"
LABELS = ("What happened", "Why, probably", "Check first", "Also affected")  # printed bold
GONE = UNREACHABLE.replace("enotfound", r"\yenotfound") + r"|server ?selection|connection .{0,80}(failed|closed|refused)|closed the connection"  # as PostgreSQL reads it (\y: a word begins); FileNotFoundError is something else
_GONE = re.compile(GONE.replace(r"\y", r"\b"), re.I)
_LATE = re.compile(r"time[d-]?[ _-]?out|deadline", re.I)
_FILE = re.compile(r"FileNotFound|ENOENT|no such file", re.I)
_MEMORY = re.compile(r"out of memory|heap space|MemoryError|\bOOM", re.I)
_BUG = re.compile(r"\b(KeyError|TypeError|AttributeError|IndexError|NameError|ReferenceError|SyntaxError|UnboundLocalError|NullPointerException|ClassCastException|IndexOutOfBounds\w*|NullReferenceException|undefined method|nil pointer|is not a function|of undefined)\b", re.I)
_LIBRARY = {"postgresql": r"psycopg|asyncpg|postgres|\bpq:", "mongodb": r"mongo", "mysql": r"mysql|mariadb", "redis": r"redis", "mssql": r"pyodbc|sqlserver|mssql", "oracle": r"oracledb|\bORA-"}
PRODUCT = {"postgresql": "PostgreSQL", "mongodb": "MongoDB", "mysql": "MySQL", "mariadb": "MariaDB", "redis": "Redis", "mssql": "SQL Server", "oracle": "Oracle"}

CHECK = {
    "website": "Is the web server or the hosting running? Has the domain or the certificate expired?",
    "backend": "Is the server or container running? Read its last log lines, then start it again.",
    "errors": "The error above, and what changed last. If it began with a new version, go back to the old one.",
    "database": "Is the database running? Are its address, password and network rules still right?",
    "slow database": "Does the database have too much work? Is there a new slow query or a missing index?",
    "slow": "Does it have more work than usual? What changed last? Is an outside service that it calls slow?",
    "signin": "Was the sign-in key (for example JWT_SECRET) or another sign-in setting changed?",
}


def name(service: str) -> str:
    return f"the database {PRODUCT.get(service[3:], service[3:])}" if service.startswith("db:") else service


def quote(text: str) -> str:
    """The first line of an error, short enough for a message."""
    line = " ".join(text.strip().split("\n")[0].split())
    return line if len(line) <= 160 else line[:157] + "..."


def unreachable(text: str) -> bool:
    return bool(_GONE.search(text))


def database_of(text: str, used: list[dict]) -> str | None:
    """Which database an error text is about. `used`: the databases that this service normally reaches (db, port). Only a clear match counts."""
    if not unreachable(text):
        return None
    ports = set(re.findall(r"(?:\bport[ =:]+|:)(\d{2,5})\b", text, re.I))
    hit = {u["db"] for u in used if u["port"] and str(u["port"]) in ports}
    if not hit:
        hit = {u["db"] for u in used if (lib := _LIBRARY.get(u["db"])) and re.search(lib, text, re.I)}
    return hit.pop() if len(hit) == 1 else None


def why(service: str, kind: str, errors: list[dict], callers: set[str]) -> str:
    """One or two sentences. `errors`: the errors of the last minutes, the most frequent first (service, db, text, n)."""
    if kind == "signin":
        return "Users who send a sign-in are refused. Often the sign-in key or its setting was changed. It can also be somebody who tries passwords."
    if kind == "gone":  # its own last errors say nothing about why it is away
        errors = [e for e in errors if e["service"] != service]
    if kind == "latency":
        return "It answers, but much slower than before. That comes from too much work, a slow step inside, or something slow that it waits for."
    mine = [e for e in errors if (f"db:{e['db']}" if e["db"] else e["service"]) == service]
    if service.startswith("db:") and not mine:
        mine = [e for e in errors if e["service"] in callers and unreachable(e["text"])]
    told_by_callers = not mine
    if told_by_callers:
        mine = [e for e in errors if e["service"] in callers and unreachable(e["text"])]
    if kind == "silent" and not mine:
        return "The program or its server has probably stopped: nothing arrives from it any more. It can also be the connection to AEGIS."
    if not mine:
        return "Not known yet. The platform reported no error text."
    text, said = mine[0]["text"], quote(mine[0]["text"])
    if service.startswith("db:"):
        first = f"{mine[0]['service']} cannot connect to it." if unreachable(text) else f"{mine[0]['service']} gets errors from it."
    elif told_by_callers:
        first = f"It has probably stopped: {mine[0]['service']} cannot connect to it."
    elif _MEMORY.search(text):
        first = "It has no memory left."
    elif _BUG.search(text):
        first = "This looks like a bug in the program code."
    elif _FILE.search(text):
        first = "A file that it needs is missing."
    elif unreachable(text):
        first = "It cannot connect to something that it needs."
    elif _LATE.search(text):
        first = "It waits for something that does not answer in time."
    else:
        first = "The program reports an error."
    return f"{first} The error says: \"{said}\""


def website(said: str) -> str:
    code = re.fullmatch(r"HTTP (\d{3})", said)
    if code:
        c = code[1]
        return f"The server is there, but answers with an error of its own ({said})." if c[0] == "5" else f"The address is not found on the server any more ({said})." if c == "404" else f"The server refuses visitors ({said})."
    return {"No answer in time": "The server does not answer in time. It is overloaded or has stopped.", "The certificate is not valid": "The security certificate is not valid. It has probably expired.",
            "The name was not found (DNS)": "The web address is not known any more. The domain has expired or its DNS setting was changed."}.get(said, f"The server cannot be reached ({said}).")


def group(service: str, kind: str) -> str | None:
    """Which of the urgent faults a sign belongs to. None: it is told, but not as one of the five."""
    if kind == "signin":
        return "signin"
    if service.startswith("db:") or kind == "database":
        return "database"
    return {"errors": "errors", "health": "backend", "gone": "backend", "silent": "backend", "crash": "backend"}.get(kind)


def head(service: str, kind: str, stopped: bool = False, slow: bool = False) -> str | None:
    """The first line. `stopped`: nobody can connect to it."""
    g, n = group(service, kind), name(service)
    if g == "signin":
        return f"URGENT: Many users cannot sign in ({n})"
    if g == "database":
        n = n if n.startswith("the") else f"the database behind {n}"
        return f"URGENT: {n[0].upper()}{n[1:]} " + ("is very slow" if slow else "cannot be reached" if stopped else "has trouble")
    if g == "backend" or g == "errors" and stopped:
        return f"URGENT: {n} " + ("crashed" if kind == "crash" else "has stopped" if kind == "silent" else "does not answer")
    return f"URGENT: Server errors in {n}" if g == "errors" else None


def lines(happened: list[str], reason: str, more: list[str], first: str | None, affected: list[str]) -> list[str]:
    out = [f"What happened: {happened[0]}", f"Why, probably: {reason}", *more]
    if affected:
        out.insert(1, "Also affected: " + ", ".join(affected[:6]) + (f" and {len(affected) - 6} more" if len(affected) > 6 else ""))
    return [*out, *([f"Check first: {first}"] if first else []), ASK]
