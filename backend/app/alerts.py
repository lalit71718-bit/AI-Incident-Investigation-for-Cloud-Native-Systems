"""Tells a company's people about an incident: by email (Brevo, mail.py) and in one Slack channel (incoming webhook).

An alert that cannot be sent never stops the incident. The Slack address is a secret: it is never logged and never sent to the page."""
from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from html import escape
from urllib.parse import quote

import httpx

from . import db, guard, mail, slack as slack_app, tenancy, urgent

log = logging.getLogger("aegis.alerts")
logging.getLogger("httpx").setLevel(logging.WARNING)  # its INFO lines hold the whole address, and the Slack address is a secret
LOUD = ("critical", "high")  # other incidents send nothing
ROLES = tuple(tenancy.ROLES)  # every member; each of them can switch it off for themselves
MAX_PEOPLE = 20
DAY = 86400.0
SLACK = re.compile(r"https://hooks\.slack\.com/services/[A-Za-z0-9]{1,40}/[A-Za-z0-9]{1,40}/[A-Za-z0-9]{1,80}")
_pool = ThreadPoolExecutor(2, thread_name_prefix="alerts")


def later(fn, *args) -> None:
    """Outside the request: an email service that is slow must not make anybody wait."""
    def work():
        try:
            fn(*args)
        except Exception as e:  # noqa: BLE001
            log.warning("alert not sent: %s", type(e).__name__)

    _pool.submit(work)


def link(incident_id: str, page: str = "") -> str | None:
    web = mail.web_address()
    return f"{web}/workbench{page}?incident={quote(incident_id, safe='')}" if web else None


Links = str | list[tuple[str, str]] | None  # one address, or several with their own words


def _links(to: Links) -> list[tuple[str, str]]:
    return [("Open in AEGIS", to)] if isinstance(to, str) else to or []


def _label(line: str) -> tuple[str, str]:
    """"What happened: ..." in two parts, so that the first words can be bold."""
    first, colon, rest = line.partition(": ")
    return (first + ":", " " + rest) if colon and first in urgent.LABELS else ("", line)


def _slack_text(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def message(head: str, lines: list[str], to: Links) -> dict:
    end = "   |   ".join(f"<{url}|{words}>" for words, url in _links(to))
    text = "\n".join([f"*{_slack_text(head)}*", *(f"*{a}*{_slack_text(b)}" if a else _slack_text(b) for a, b in map(_label, lines))])
    body = text[:2900 - len(end) - 1] + (f"\n{end}" if end else "")  # the links are never cut off
    return {"text": _slack_text(head), "blocks": [{"type": "section", "text": {"type": "mrkdwn", "text": body}}]}


def slack(url: str, head: str, lines: list[str], to: Links = None) -> tuple[bool, str]:
    if not SLACK.fullmatch(url):
        return False, "The Slack address is not valid."
    try:
        r = httpx.post(url, json=message(head, lines, to), timeout=10)
    except httpx.HTTPError as e:
        log.warning("slack message not sent: %s", type(e).__name__)
        return False, "Slack could not be reached."
    if r.status_code != 200:
        log.warning("slack message refused with status %s", r.status_code)
        return False, "Slack refused the message. The address may have been removed: make a new one in Slack."
    return True, "Sent to Slack."


def _html(company: str, head: str, lines: list[str], to: Links) -> str:
    rows = "".join(f'<p style="margin:0 0 10px;font-size:15px;line-height:1.5;word-break:break-word">{f"<strong>{escape(a)}</strong>" if a else ""}{escape(b)}</p>' for a, b in map(_label, lines))
    button = "".join(f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin-top:16px"><tr><td style="background:#e048c4;border-radius:999px"><a href="{escape(url)}" style="display:inline-block;padding:14px 28px;font-size:16px;font-weight:bold;color:#050505;text-decoration:none">{escape(words)}</a></td></tr></table>' for words, url in _links(to))
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(head)}</title></head>
<body style="margin:0;padding:0;background:#ece8dc;font-family:Arial,Helvetica,sans-serif;color:#050505">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#ece8dc"><tr><td align="center" style="padding:32px 16px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:#fffdf6;border-radius:18px;overflow:hidden">
<tr><td style="background:#050505;padding:22px 32px;font-size:20px;font-weight:bold;letter-spacing:2px;color:#ffffff"><span style="color:#e048c4">&#9650;</span>&nbsp; AEGIS</td></tr>
<tr><td style="padding:32px"><h1 style="margin:0 0 16px;font-size:23px;line-height:1.3">{escape(head)}</h1>{rows}{button}</td></tr>
<tr><td style="padding:18px 32px;background:#f5f1e4;font-size:12px;line-height:1.5;color:#5b594f">You get this because you belong to {escape(company)} on AEGIS. You can switch these emails off on the Monitoring page.</td></tr>
</table></td></tr></table></body></html>"""


def email(company: str, to: str, head: str, lines: list[str], url: Links) -> tuple[bool, str]:
    if not mail.enabled():
        return False, "Emails are not set up on this server."
    if guard.limiter.check_all([(f"alert-to:{to}", 20), ("alert:global", guard._int("AEGIS_ALERT_MAIL_PER_DAY", 150))], DAY):
        log.warning("alert email not sent: daily limit")
        return False, "The daily limit for emails is reached."
    return mail.post(to, f"[{company}] {head}", _html(company, head, lines, url), "alert")


def to_slack(org_id: str, url: str | None, head: str, lines: list[str], to: Links = None) -> tuple[bool, str] | None:
    """Through the connected channel, or else the pasted address. None: neither is there."""
    return slack_app.post(org_id, head, lines, to) or (slack(url, head, lines, to) if url else None)


def send(org_id: str, incident_id: str, head: str, lines: list[str], *, emails: bool = True, ask: str | None = None) -> None:
    """`ask`: the page where AEGIS suggests something. The message then has two links: one for the person who takes it, one for the suggestion."""
    with db.read() as conn:
        s = conn.execute("SELECT o.name, coalesce(a.email_on, true) AS email_on, a.slack_url FROM organizations o LEFT JOIN alert_settings a ON a.org_id=o.id WHERE o.id=%s AND o.closed_at IS NULL", (org_id,)).fetchone()
        people = conn.execute(
            """SELECT u.email FROM memberships m JOIN users u ON u.id=m.user_id WHERE m.org_id=%s AND m.role = ANY(%s)
               AND NOT EXISTS (SELECT 1 FROM alert_mutes x WHERE x.org_id=m.org_id AND x.user_id=m.user_id) ORDER BY m.created_at LIMIT %s""", (org_id, list(ROLES), MAX_PEOPLE)).fetchall() if emails else []
    if not s:
        return
    to: Links = link(incident_id)
    if to and ask:
        to = [("I will fix it", to), ("Show what AEGIS suggests", link(incident_id, ask))]
    if not guard.limiter.check(f"alert-slack:{org_id}", 100, DAY):
        try:
            to_slack(org_id, s["slack_url"], f"{s['name']}: {head}", lines, to)
        except Exception as e:  # noqa: BLE001  the emails must still go out
            log.warning("slack message not sent: %s", type(e).__name__)
    if emails and s["email_on"]:
        for p in people:
            email(s["name"], p["email"], head, lines, to)


def opened(org_id: str, incident_id: str, title: str, severity: str | None, alerts: list[str]) -> None:
    """For incidents that a person or an alerting tool reported."""
    if severity in LOUD:
        later(lambda: send(org_id, incident_id, f"{severity.capitalize()}: {title}", [*alerts[:5], urgent.ASK], ask="/investigation"))
