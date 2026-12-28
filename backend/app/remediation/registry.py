"""The allowlist: every action that AEGIS can propose. Nothing outside this file can be proposed, and only an action with `operation` can be executed.

An action is data, never a command. `operation` names one fixed operation of the agent beside the test shop (lab/control.py), which has its own allowlist."""
from __future__ import annotations

import re
from dataclasses import dataclass

LEVELS = ("low", "medium", "high")
SERVICE = re.compile(r"[a-z0-9][a-z0-9._-]{0,62}")
DATABASE = re.compile(r"db:[a-z0-9][a-z0-9._-]{0,40}")


@dataclass(frozen=True)
class Action:
    id: str
    name: str
    description: str
    target: str                       # service or database
    preconditions: tuple[str, ...]
    expected: str
    risk: str
    risks: tuple[str, ...]
    rollback: str
    verification: str
    operation: str | None = None      # None: recommendation and dry run only
    why_not_executable: str = ""
    timeout_s: int = 60
    window_s: int = 300               # how long recovery is watched. The same five minutes as in the timeline of an investigation
    permissions: tuple[str, ...] = ("remediation:approve", "remediation:execute")

    def fits(self, target: str) -> bool:
        return bool((SERVICE if self.target == "service" else DATABASE).fullmatch(target))

    def public(self) -> dict:
        return {"id": self.id, "name": self.name, "description": self.description, "targetType": self.target, "preconditions": list(self.preconditions), "requiredPermissions": list(self.permissions), "expectedImpact": self.expected, "risk": self.risk,
                "risks": list(self.risks), "timeoutSeconds": self.timeout_s, "dryRun": True, "executable": self.operation is not None, "whyNotExecutable": "" if self.operation else self.why_not_executable, "verification": self.verification, "verificationSeconds": self.window_s, "rollback": self.rollback}


_COMMON = ("A person confirmed the cause, and it comes from the newest investigation", "The telemetry of the last minutes still shows the trouble")
_NOT_HERE = "AEGIS has no connection to a system that could do this safely. A person has to do it outside AEGIS."

ACTIONS: dict[str, Action] = {a.id: a for a in (
    Action(
        id="restart-service", name="Restart one service", target="service", operation="restart", risk="medium",
        description="Stops the one running copy of the service and starts it again with the same version and settings.",
        preconditions=(*_COMMON, "The test shop is connected for this company and environment, and it knows the service", "No other change runs in this environment, and the last one has been watched to its end"),
        expected="A faulty state in the memory of the service is gone. Requests to the service succeed again.",
        risks=("The service does not answer for some seconds, so requests in this time fail", "Work that the service holds only in its memory is lost", "A wrong version, setting or stored value stays: a restart does not repair it, and the trouble can come back"),
        rollback="Not needed: version, settings and stored data stay the same. If the service does not start again, a person has to look at it.",
        verification="Failed requests, response time, reachability and error lines of the service and of the services it affected, 5 minutes before and 5 minutes after"),
    Action(
        id="rollback-release", name="Take the new version back", target="service", operation="rollback", risk="medium", timeout_s=110,  # the website waits about two minutes for an answer
        why_not_executable="AEGIS received no message that a new version of this service went live shortly before the trouble, so there is nothing that it could take back.",
        description="Undoes one change in Git with a new commit, and sends it through the normal pipeline: test, build, deploy. Nothing is deleted from the history.",
        preconditions=(*_COMMON, "The pipeline told AEGIS that a new version of the service went live shortly before the trouble", "This version still runs, and Git has no newer change", "No other change runs in this environment, and the last one has been watched to its end"),
        expected="The program is the same as before the new version. If the new version is the reason, the failures stop.",
        risks=("The service does not answer for some seconds while the version is changed, so requests in this time fail", "What the new version brought is gone for the users until it is repaired", "The older program may not fit data that the new one has already changed"),
        rollback="Take back the commit that AEGIS made. Then the new version goes through the pipeline again.",
        verification="Failed requests, response time, reachability and error lines of the service and of the services it affected, 5 minutes before and 5 minutes after"),
    Action(
        id="scale-service", name="Give the service more capacity", target="service", risk="medium", why_not_executable=_NOT_HERE,
        description="Starts more copies of the service, or raises its limit for CPU or memory.",
        preconditions=(*_COMMON, "The service is at its limit, and there is room for more"),
        expected="The load is shared, so waiting times and overload go down.",
        risks=("More copies can overload what the service calls, for example its database", "Higher cost while they run", "If a fault in the program uses up the capacity, the trouble only comes later"),
        rollback="Go back to the earlier number of copies and limits.", verification="CPU, memory and response time of the service"),
    Action(
        id="restore-database", name="Bring the database back", target="database", risk="high", why_not_executable=_NOT_HERE,
        description="Checks whether the database runs and accepts connections, and brings it back.",
        preconditions=(*_COMMON, "Somebody who may change this database has checked its state and its last backup"),
        expected="Services that need the database can work again.",
        risks=("Data that was not saved yet can be lost", "A restart can take long while the database repairs itself", "Every service that uses the database stops during this time"),
        rollback="Depends on the database. A backup must exist before anything is changed.", verification="Calls to the database and the requests of the services that use it"),
)}
