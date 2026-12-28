"""Emails (invitations here, alerts in alerts.py), through Brevo's web API (free Render servers block the usual email ports).

Off until all three settings are there: AEGIS_MAIL_KEY, AEGIS_MAIL_FROM, AEGIS_WEB_URL. An email that cannot be sent never stops the
invitation: the person who invites still gets the link. The secret link and the key are never logged.
"""
from __future__ import annotations

import logging
import os
import re
from html import escape
from urllib.parse import urlsplit

import httpx

from . import guard

log = logging.getLogger("aegis.mail")
API = "https://api.brevo.com/v3/smtp/email"
DAY = 86400.0

CAN = {  # what the role may do, in one sentence
    "owner": "You can do everything in this company, including choosing other owners.",
    "admin": "You can manage people and settings, investigate incidents and approve fixes.",
    "manager": "You can investigate incidents, review diagnoses and approve fixes.",
    "sre": "You can investigate incidents, review diagnoses and approve fixes.",
    "developer": "You can report incidents and investigate them.",
    "auditor": "You can read and download incidents, evidence and reports.",
}


def web_address() -> str | None:
    """Of the website. It comes from the server's settings, never from the request."""
    u = urlsplit(os.environ.get("AEGIS_WEB_URL", "").strip())
    return f"{u.scheme}://{u.netloc}" if u.hostname and (u.scheme == "https" or u.hostname in ("localhost", "127.0.0.1")) else None


def settings() -> tuple[str, str, str] | None:
    key, sender = (os.environ.get(n, "").strip() for n in ("AEGIS_MAIL_KEY", "AEGIS_MAIL_FROM"))
    web = web_address()
    return (key, sender, web) if key and "@" in sender and web else None


def enabled() -> bool:
    return settings() is not None


def _looks_like_a_link(text: str) -> bool:
    return bool(re.search(r"://|www\.|@|\w\.[a-z]{2,}(\W|$)", text, re.I))


def invitation(company: str, role: str, role_label: str, invited_by: str, email: str, link: str, days: int, slack: dict | None = None, join: str | None = None) -> tuple[str, str]:
    """Subject and HTML. Tables and inline styles, because many mail programs ignore everything else."""
    c, r, by, to, url = (escape(x, quote=True) for x in (company, role_label, invited_by, email, link))
    row = '<tr><td style="padding:10px 0;border-bottom:1px solid #e6e1d2;font-size:14px;color:#5b594f;width:120px">{}</td><td style="padding:10px 0;border-bottom:1px solid #e6e1d2;font-size:15px;color:#050505;font-weight:bold;word-break:break-word">{}</td></tr>'
    a = lambda to, text: f'<a href="{escape(to, quote=True)}" style="color:#9b1c7f">{text}</a>'  # noqa: E731
    channel = f'open the Slack channel #{escape(slack["channel"])}' if slack else ""
    says = (f"Get alerts at once: {a(join, f'join the Slack of {c}')}" + (f", then {a(slack['link'], channel)}." if slack else ".") if join
            else f"Get alerts at once: {a(slack['link'], channel)}. You need to be in the Slack of {c}." if slack else "")
    chat = f'<p style="margin:18px 0 0;font-size:14px;line-height:1.55;color:#5b594f">{says}</p>' if says else ""
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Join {c} on AEGIS</title></head>
<body style="margin:0;padding:0;background:#ece8dc;font-family:Arial,Helvetica,sans-serif;color:#050505">
<div style="display:none;max-height:0;overflow:hidden">{by} invites you to join {c} as {r}.</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#ece8dc"><tr><td align="center" style="padding:32px 16px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:#fffdf6;border-radius:18px;overflow:hidden">
<tr><td style="background:#050505;padding:22px 32px;font-size:20px;font-weight:bold;letter-spacing:2px;color:#ffffff"><span style="color:#e048c4">&#9650;</span>&nbsp; AEGIS</td></tr>
<tr><td style="padding:32px">
<h1 style="margin:0 0 12px;font-size:25px;line-height:1.25">Join {c}</h1>
<p style="margin:0 0 20px;font-size:16px;line-height:1.55">Hello,<br><br><b>{by}</b> invites you to work with <b>{c}</b> on AEGIS, where teams investigate problems in their cloud services.</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{row.format("Company", c)}{row.format("Your role", r)}{row.format("Your account", to)}</table>
<p style="margin:18px 0 26px;font-size:15px;line-height:1.55">{CAN[role]}</p>
<table role="presentation" cellpadding="0" cellspacing="0"><tr><td style="background:#e048c4;border-radius:999px"><a href="{url}" style="display:inline-block;padding:15px 30px;font-size:16px;font-weight:bold;color:#050505;text-decoration:none">Open the invitation</a></td></tr></table>
<p style="margin:26px 0 0;font-size:14px;line-height:1.55;color:#5b594f">Sign in, or create an account, with <b>{to}</b>. The link is private and works for {days} days, so please do not forward it.</p>
{chat}
<p style="margin:16px 0 0;font-size:12px;line-height:1.5;color:#5b594f">If the button does not work, copy this address into your browser:<br><a href="{url}" style="color:#9b1c7f;word-break:break-all">{url}</a></p>
</td></tr>
<tr><td style="padding:18px 32px;background:#f5f1e4;font-size:12px;line-height:1.5;color:#5b594f">You did not expect this? Ignore this email and nothing happens. AEGIS never asks for your password by email.</td></tr>
</table></td></tr></table></body></html>"""
    return f"{company} invites you to AEGIS as {role_label}", html


def _why(r: httpx.Response, key: str) -> str:
    """The reason for the log, in our own words: the service's answer could repeat an address or a key."""
    if key.startswith("xsmtpsib-"):
        return "AEGIS_MAIL_KEY is an SMTP key, an API key is needed"
    try:
        said = str(r.json().get("message", "")).lower()
    except (ValueError, AttributeError):
        said = ""
    if re.search(r"\bip\b", said):
        return "this server's IP address is not authorized in Brevo"
    if r.status_code == 401:
        return "the key was not accepted"
    return "the sender address was not accepted" if "sender" in said else "no known reason"


def send_invitation(company: str, role: str, role_label: str, invited_by: str, email: str, token: str, days: int, slack: dict | None = None, join: str | None = None) -> tuple[bool, str]:
    """(sent, what to tell the person who invites). Anyone can open an account, so the number of emails is limited."""
    s = settings()
    if not s:
        return False, "Emails are not set up on this server. Send the link yourself."
    if _looks_like_a_link(company):  # otherwise strangers could advertise a website through the company name
        return False, "The company name looks like a web address, so no email was sent. Send the link yourself."
    wait = guard.limiter.check_all([(f"mail-to:{email}", 3), (f"mail-by:{invited_by}", 20), ("mail:global", guard._int("AEGIS_MAIL_PER_DAY", 100))], DAY)
    if wait:
        return False, "The daily limit for emails is reached. Send the link yourself."
    subject, html = invitation(company, role, role_label, invited_by, email, f"{s[2]}/invite#{token}", days, slack, join)
    sent, note = post(email, subject, html, "invitation")
    return sent, note if sent else f"{note} Send the link yourself."


def post(email: str, subject: str, html: str, what: str) -> tuple[bool, str]:
    """One email to one person. `what` is only for the log."""
    s = settings()
    if not s:
        return False, "Emails are not set up on this server."
    key, sender, _ = s
    try:
        r = httpx.post(API, headers={"api-key": key, "accept": "application/json"}, timeout=10,
                       json={"sender": {"name": "AEGIS", "email": sender}, "to": [{"email": email}], "subject": subject, "htmlContent": html})
    except httpx.HTTPError as e:
        log.warning("%s email not sent: %s", what, type(e).__name__)
        return False, "The email could not be sent."
    if r.status_code not in (200, 201, 202):
        log.warning("%s email refused with status %s: %s", what, r.status_code, _why(r, key))
        return False, "The email service refused the email."
    return True, f"Email sent to {email}."
