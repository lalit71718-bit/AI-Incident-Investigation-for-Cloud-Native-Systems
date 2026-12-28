"""The only way out of AEGIS: a small agent beside the isolated test shop (lab/control.py). AEGIS runs no command itself and holds no cluster credentials.

It exists only when the operator of the server names all of it: address, token, company and environment. The address must be on the same computer. On a public
server (AEGIS_PUBLIC=1) it never exists, whatever else is set. Nothing here comes from a request except the id of the run, a checked service name and, for
taking a release back, the commit that the recommendation names."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from .. import guard

HOSTS = {"127.0.0.1", "localhost", "::1", "host.docker.internal"}
OPERATIONS = {"restart", "rollback"}
COMMIT = re.compile(r"[0-9a-f]{40}")
STATUS_S = 5


class Failed(Exception):
    """The agent said clearly that it did not work. `attempted`: the service was touched all the same."""

    def __init__(self, message: str, attempted: bool = False):
        super().__init__(message)
        self.attempted = attempted


class Unknown(Exception):
    """No clear answer: the operation may have happened."""

    def __init__(self, message: str, timeout: bool = False):
        super().__init__(message)
        self.timeout = timeout


@dataclass(frozen=True)
class Shop:
    url: str
    token: str

    def _client(self, seconds: float) -> httpx.Client:
        return httpx.Client(base_url=self.url, timeout=httpx.Timeout(seconds, connect=STATUS_S), trust_env=False, follow_redirects=False, headers={"authorization": f"Bearer {self.token}"})

    def status(self) -> dict[str, dict]:
        """The services that the agent may touch, and whether they run. Changes nothing."""
        try:
            with self._client(STATUS_S) as c:
                r = c.get("/status")
            if r.status_code != 200:
                raise Failed(f"The agent of the test shop answered {r.status_code}.")
            return {str(s["service"]): {"state": str(s["state"])[:40], "startedAt": str(s.get("startedAt") or "")[:40], "version": str(s.get("version") or "")[:40], "commit": str(s.get("commit") or "")[:40]} for s in r.json()["services"]}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise Failed("The agent of the test shop did not answer.") from None

    def run(self, operation: str, service: str, run_id: str, seconds: float, commit: str | None = None) -> dict:
        if operation not in OPERATIONS:
            raise Failed("This operation is not on the list.")
        order = {"operation": operation, "service": service, "run": run_id}
        if operation == "rollback":
            if not COMMIT.fullmatch(commit or ""):
                raise Failed("The recommendation names no commit.")
            order["commit"] = commit
        try:
            with self._client(seconds) as c:
                r = c.post("/run", json=order)
        except httpx.ConnectError:
            raise Failed("The agent of the test shop could not be reached. Nothing was executed.") from None
        except httpx.TimeoutException:
            raise Unknown(f"The agent gave no answer within {seconds:.0f} seconds. The change may have happened.", timeout=True) from None
        except httpx.HTTPError:
            raise Unknown("The connection to the agent broke off. The change may have happened.") from None
        try:
            d = r.json()
            out = {k: str(d[k])[:200] for k in ("operation", "service", "startedBefore", "startedAfter", "state", "version", "commit", "takenBack", "branch") if d.get(k)}
            message, attempted = str(d.get("error") or "")[:300], d.get("attempted") is True
        except (ValueError, AttributeError):
            raise Unknown("The agent gave an answer that AEGIS does not understand. The change may have happened.") from None
        if r.status_code != 200:
            raise Failed(message or f"The agent answered {r.status_code}.", attempted)
        # An answer "ok" is not taken on trust: the service must be the wanted one, run again, and have a new start time.
        if out.get("service") != service or out.get("state") != "running" or not out.get("startedAfter") or out.get("startedAfter") == out.get("startedBefore"):
            raise Failed("The agent answered, but the service was not started again.", True)
        if operation == "rollback" and (out.get("takenBack") != commit or not COMMIT.fullmatch(out.get("commit", "")) or out["commit"] == commit):
            raise Failed("The agent answered, but it did not say that this change was taken back.", True)
        return out


def configured() -> bool:
    """Can this server execute anything at all? If not, no execution can need its attention."""
    return not guard.is_public() and bool(os.environ.get("AEGIS_DEMO_CONTROL_URL", "").strip())


def connected(org_id: str, environment: str, data_class: str) -> tuple[Shop | None, str]:
    """The test shop for exactly this company and environment, or None and the reason. The reason says nothing about other companies."""
    get = lambda n: os.environ.get(f"AEGIS_DEMO_CONTROL_{n}", "").strip()
    url, token, org, env = get("URL").rstrip("/"), get("TOKEN"), get("ORG"), get("ENVIRONMENT")
    if guard.is_public():
        return None, "This AEGIS server is public. It executes nothing; only dry runs are possible."
    if not all((url, token, org, env)) or org != org_id or env != environment:
        return None, "No isolated test shop is connected for this company and environment, so nothing can be executed. The dry run is possible."
    if data_class != "synthetic":
        return None, "Only incidents of the synthetic test shop can be acted on."
    try:
        parts = urlsplit(url)
        fine = parts.scheme == "http" and parts.hostname in HOSTS and parts.port and not parts.path and not parts.username and not parts.query
    except ValueError:
        fine = False
    if not fine or len(token) < 32:
        return None, "The connection to the test shop is not set up correctly, so nothing can be executed."
    return Shop(url, token), ""
