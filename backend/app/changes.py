"""Code changes from GitHub: every push to the main branch, as evidence next to an incident.

- GitHub sends a signed message (webhook). AEGIS gets who, when, which files and the first line of the message; it has no access to the code.
- A change shortly before a fault is a hint, not a proof. It is shown next to the investigation and never changes its result.
- A file belongs to a service when a folder, the file itself or the repository has the name of the service."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs

from .body import check, refused
from .core import redact

BEFORE, MAX_FILES, KEEP, SHOWN = timedelta(hours=24), 200, 1000, 10
MAX_SOURCES = 10


def signed(secret: str, body: bytes, header: str) -> bool:
    return hmac.compare_digest(("sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()).encode(), header.encode())


def read(body: bytes, mime: str) -> dict:
    """GitHub sends JSON, or JSON inside a form (its default)."""
    try:
        text = body.decode()
        if mime == "application/x-www-form-urlencoded":
            text = parse_qs(text, strict_parsing=True)["payload"][0]
        value = json.loads(text)
    except (ValueError, KeyError, RecursionError):
        raise refused("invalid JSON") from None
    check(value)
    if not isinstance(value, dict):
        raise refused("invalid JSON")
    return value


def _text(v, size: int) -> str:
    return " ".join(v.split())[:size] if isinstance(v, str) else ""


def repo_name(p: dict) -> str:
    return _text((p.get("repository") if isinstance(p.get("repository"), dict) else {}).get("full_name"), 200)


def push(p: dict) -> dict | None:
    """One change, or None: another branch, a tag, or a deleted branch."""
    r = p.get("repository") if isinstance(p.get("repository"), dict) else {}
    head = p.get("head_commit") if isinstance(p.get("head_commit"), dict) else None
    sha = p.get("after")
    if p.get("deleted") or not head or not repo_name(p) or p.get("ref") != f"refs/heads/{r.get('default_branch')}" or not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha)):
        return None
    commits = [c for c in p.get("commits") if isinstance(c, dict)] if isinstance(p.get("commits"), list) else []
    files = sorted({f for c in commits or [head] for k in ("added", "modified", "removed") if isinstance(c.get(k), list) for f in c[k] if isinstance(f, str)})
    url = head.get("url")
    lines = head["message"].strip().splitlines() if isinstance(head.get("message"), str) else []
    who = p.get("pusher") if isinstance(p.get("pusher"), dict) else {}
    return {"repo": repo_name(p), "sha": sha, "author": redact(_text(who.get("name"), 100)) or "unknown", "message": redact(_text(lines[0] if lines else "", 200)), "commits": max(1, len(commits)),
            "files": [redact(f[:300]) for f in files[:MAX_FILES]], "files_all": len(files), "url": url if isinstance(url, str) and re.fullmatch(r"https://github\.com/[\w./-]{1,300}", url) else None}


def save(conn, source: dict, c: dict) -> bool:
    """False: it was known already (GitHub can send a message twice)."""
    new = conn.execute("""INSERT INTO code_changes (org_id,source_id,repo,sha,author,message,commits,files,files_all,url) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                          ON CONFLICT (source_id, sha) DO NOTHING RETURNING id""", (source["org_id"], source["id"], c["repo"], c["sha"], c["author"], c["message"], c["commits"], c["files"], c["files_all"], c["url"])).fetchone()
    conn.execute("DELETE FROM code_changes WHERE org_id=%s AND id IN (SELECT id FROM code_changes WHERE org_id=%s ORDER BY at DESC, id DESC OFFSET %s)", (source["org_id"], source["org_id"], KEEP))
    return bool(new)


def _core(name: str) -> str:
    n = re.sub(r"[^a-z0-9]", "", name.lower())
    for end in ("service", "svc"):
        if n.endswith(end) and len(n) > len(end) + 1:
            return n[: -len(end)]
    return n


def touches(repo: str, files: list[str], service: str) -> bool:
    if service.startswith("db:") or len(want := _core(service)) < 2:
        return False
    if _core(repo.split("/")[-1]) == want:
        return True
    names = (x for f in files for x in (*f.split("/")[:-1], f.split("/")[-1].split(".")[0]))
    return any(_core(x) == want for x in names)


def near(conn, org: str, incident_id: str) -> list[dict]:
    """Changes from a day before the incident until its end. Those that touch a suspected service come first, then the nearest before the beginning."""
    i = conn.execute("SELECT coalesce(started_at, created_at) AS start, coalesce(ended_at, now()) AS stop FROM incidents WHERE id=%s AND org_id=%s", (incident_id, org)).fetchone()
    if not i:
        return []
    v = conn.execute("SELECT hypotheses, context->'observed' AS observed FROM investigations WHERE org_id=%s AND incident_id=%s ORDER BY created_at DESC LIMIT 1", (org, incident_id)).fetchone() or {}
    suspects = list(dict.fromkeys(h["service"] for h in v.get("hypotheses") or []))
    seen = suspects + [s for s in dict.fromkeys(o["service"] for o in v.get("observed") or []) if s not in suspects]
    out = []
    for r in conn.execute("SELECT * FROM code_changes WHERE org_id=%s AND at >= %s AND at <= %s ORDER BY at DESC LIMIT 200", (org, i["start"] - BEFORE, i["stop"])).fetchall():
        hit = [s for s in seen if touches(r["repo"], r["files"], s)]
        out.append({"repo": r["repo"], "sha": r["sha"], "at": r["at"].isoformat(), "author": r["author"], "message": r["message"], "commits": r["commits"], "files": r["files"][:20], "filesAll": r["files_all"], "url": r["url"],
                    "services": hit, "suspect": any(s in suspects for s in hit), "after": r["at"] > i["start"], "minutes": round(abs((i["start"] - r["at"]).total_seconds()) / 60)})
    return sorted(out, key=lambda c: (c["after"], not c["suspect"], not c["services"], c["minutes"]))[:SHOWN]


def ago(minutes: int) -> str:
    return "less than a minute" if minutes < 1 else f"{minutes} minute{'s' * (minutes != 1)}" if minutes < 90 else f"{round(minutes / 60)} hours"


def line(c: dict) -> str:
    where = f", touches {', '.join(c['services'][:3])}" if c["services"] else ""
    return f"Code change {ago(c['minutes'])} before it began: {c['repo']} {c['sha'][:7]} by {c['author']}, \"{c['message'][:100]}\"{where}. A hint, not a proof."
