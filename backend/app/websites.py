"""One website belongs to one company on AEGIS, so that nobody sets up the same project (Slack, keys, team) twice by accident.

- The same website means the same name in the address. http or https, "www.", a port, capital letters and the page after the name make no difference.
- A company may check several pages of its own website. Companies that already shared a website before this rule keep it; nothing is merged or deleted.
- A person who is a member of the other company is told which one it is and can open it. Everybody else learns only that the website is used, never by whom.
- Nobody has to prove that a website is theirs. Removing the address from its company, or closing the company, makes it free again."""
from __future__ import annotations

import uuid
from urllib.parse import urlsplit

from . import live_checks, repo
from .tenancy import AccessError


def site(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") and host.count(".") > 1 else host


async def read(value) -> str:
    """The cleaned address, after checking that it is public."""
    try:
        url = live_checks.clean_url(value)
        await live_checks.public_ip(urlsplit(url).hostname)
    except live_checks.Refused as e:
        raise AccessError(400, str(e).rstrip(".") + ".", "invalid") from None
    return url


def _taken(conn, org_id: str, user_id: str | None, url: str) -> None:
    rows = conn.execute("SELECT org_id,url FROM live_checks l WHERE EXISTS (SELECT 1 FROM memberships m JOIN organizations o ON o.id=m.org_id WHERE m.org_id=l.org_id AND o.closed_at IS NULL)").fetchall()  # nobody can open a closed company or one without members
    users = {str(r["org_id"]) for r in rows if site(r["url"]) == site(url)}
    if not users or org_id in users:
        return
    mine = conn.execute("""SELECT o.id,o.name,o.created_at,m.role, (SELECT count(*) FROM incidents i WHERE i.org_id=o.id) AS incidents
                           FROM memberships m JOIN organizations o ON o.id=m.org_id WHERE m.user_id=%s AND o.id = ANY(%s::uuid[]) ORDER BY incidents DESC, o.created_at""", (user_id, list(users))).fetchall() if user_id else []
    raise AccessError(409, f"{site(url)} is already on AEGIS" + (", in a company you belong to." if mine else ", in a company you are not a member of."), "website_taken",
                      {"site": site(url), "companies": [{"id": str(c["id"]), "name": c["name"], "since": c["created_at"].isoformat(), "incidents": c["incidents"], "canManage": c["role"] in ("owner", "admin")} for c in mine]})


def add(conn, org_id: str, user_id: str | None, email: str | None, name: str, url: str) -> str:
    """Stores the live check, or refuses. The lock makes two requests at the same moment wait for each other."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('live_checks'))")
    n = conn.execute("SELECT count(*) AS n, count(*) FILTER (WHERE org_id=%s) AS mine, count(*) FILTER (WHERE org_id=%s AND url=%s) AS same FROM live_checks", (org_id, org_id, url)).fetchone()
    if n["same"]:
        raise AccessError(409, "This address is already checked.", "invalid")
    _taken(conn, org_id, user_id, url)
    if n["mine"] >= live_checks.MAX_PER_COMPANY:
        raise AccessError(409, f"A company can have at most {live_checks.MAX_PER_COMPANY} live checks for now.", "invalid")
    if n["n"] >= live_checks.MAX_ALL:
        raise AccessError(409, "AEGIS has no room for more live checks at the moment.", "invalid")
    cid = str(uuid.uuid4())
    conn.execute("INSERT INTO live_checks (id,org_id,name,url,created_by) VALUES (%s,%s,%s,%s,%s)", (cid, org_id, name, url, email or repo.ACTOR))
    repo.add_audit(conn, org_id, None, "live_check_added", f"Live check added: {name}, {url}", actor=email)
    return cid


def reopen(conn, org_id: str, closed_at) -> list[str]:
    """While a company was closed its websites were free. Those that another company took in the meantime are removed from it."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('live_checks'))")
    taken = {site(r["url"]) for r in conn.execute("SELECT l.url FROM live_checks l JOIN organizations o ON o.id=l.org_id WHERE l.org_id<>%s AND l.created_at > %s AND o.closed_at IS NULL", (org_id, closed_at)).fetchall()}
    lost = [r for r in conn.execute("SELECT id,url FROM live_checks WHERE org_id=%s ORDER BY created_at", (org_id,)).fetchall() if site(r["url"]) in taken]
    for r in lost:
        conn.execute("DELETE FROM live_checks WHERE id=%s", (r["id"],))
    return [r["url"] for r in lost]
