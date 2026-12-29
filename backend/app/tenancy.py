"""Which company a request acts for, and what the person may do there. Every company endpoint depends on require(...).

The company is never taken on trust: the browser may name one (header, ?org= or cookie), and it is used only if the signed-in
person is a member of it."""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from . import auth, guard

COOKIE = "aegis_org"
HEADER = "x-aegis-org"
# Holds everything stored before companies existed (migration 007). Also the only workspace when login is switched off.
ORIGINAL_ORG = "00000000-0000-0000-0000-000000000001"

ROLES = {  # highest first: nobody can give or change a role above their own
    "owner": "Organization Owner",
    "admin": "Organization Admin",
    "manager": "Engineering Manager",
    "sre": "SRE / DevOps Engineer",
    "developer": "Developer",
    "auditor": "Auditor / Viewer",
}
RANK = {r: n for n, r in enumerate(ROLES)}

_ALL = frozenset(ROLES)
PERMISSIONS: dict[str, frozenset[str]] = {
    "read": _ALL,                                                  # incidents, evidence, reports, audit history
    "incidents:submit": _ALL - {"auditor"},
    "investigate": _ALL - {"auditor"},
    "diagnosis:review": frozenset({"owner", "admin", "manager", "sre"}),   # confirm, correct, reject
    "remediation:approve": frozenset({"owner", "admin", "manager", "sre"}),  # approve or block a fix, check recovery
    "remediation:execute": frozenset({"owner", "admin", "manager", "sre"}),  # run an approved action in the isolated test shop
    "members:manage": frozenset({"owner", "admin"}),
    "org:update": frozenset({"owner", "admin"}),
    "org:close": frozenset({"owner"}),
    "telemetry:manage": frozenset({"owner", "admin"}),            # keys that send telemetry, live checks, where alerts go
}


class AccessError(Exception):
    def __init__(self, status: int, message: str, code: str, more: dict | None = None):
        super().__init__(message)
        self.status, self.message, self.code, self.more = status, message, code, more or {}


@dataclass(frozen=True)
class Ctx:
    org_id: str
    org_name: str
    role: str
    user_id: str | None
    email: str | None

    def can(self, permission: str) -> bool:
        return self.role in PERMISSIONS[permission]

    def check(self, permission: str) -> None:
        if not self.can(permission):
            raise AccessError(403, f"Your role ({ROLES[self.role]}) does not allow this. Ask an owner or admin of {self.org_name}.", "forbidden")

    def public(self) -> dict:
        return {"id": self.org_id, "name": self.org_name, "role": self.role, "roleLabel": ROLES[self.role], "permissions": [p for p in PERMISSIONS if self.can(p)]}


def current(request: Request) -> Ctx | None:
    """The company this request acts for, or None when the person has none yet."""
    user = getattr(request.state, "user", None)
    orgs = (user or {}).get("orgs") or []
    uid, email = (str(user["id"]), user["email"]) if user else (None, None)
    if not auth.required():  # local development without login: one shared workspace
        orgs = [*orgs, {"id": ORIGINAL_ORG, "name": "Local workspace", "role": "owner"}]
    if named := request.headers.get(HEADER) or request.query_params.get("org"):
        # The page says which company it is showing. If that no longer matches, refuse: never act on another company instead.
        hit = next((o for o in orgs if o["id"] == named), None)
        if not hit:
            raise AccessError(403, "You do not have access to this company. Reload the page.", "not_a_member")
    else:
        chosen = request.cookies.get(COOKIE)
        hit = next((o for o in orgs if o["id"] == chosen), orgs[0] if orgs else None)
    return Ctx(hit["id"], hit["name"], hit["role"], uid, email) if hit else None


def require(permission: str):
    """FastAPI dependency: the company context, after checking membership and role."""
    if permission not in PERMISSIONS:
        raise KeyError(permission)

    async def dependency(request: Request) -> Ctx:
        ctx = current(request)
        if ctx is None:
            raise AccessError(403, "Create a company or accept an invitation first.", "no_organization")
        ctx.check(permission)
        return ctx

    dependency.permission = permission  # read by the test that looks for unprotected endpoints
    return dependency


def set_cookie(resp, org_id: str) -> None:
    resp.set_cookie(COOKIE, org_id, max_age=365 * 24 * 3600, httponly=True, samesite="lax", secure=guard.is_public(), path="/")
