""""Connect Slack": the owner allows AEGIS in the company's own Slack, AEGIS makes a channel there and posts the alerts to it.

- Off until AEGIS_SLACK_CLIENT_ID, AEGIS_SLACK_CLIENT_SECRET and AEGIS_WEB_URL are set. A pasted webhook address (alerts.py) works without it.
- AEGIS asks for two rights only: make and manage public channels, and write messages. It cannot read any message.
- The access key of a Slack workspace is stored encrypted and is never logged or sent to the page. Two AEGIS companies in the same Slack get the same
  key from Slack, so it is only forgotten here and never revoked: that would cut off the other company. Each company has its own channel.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import re
import secrets
import time
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken

from . import db, mail, repo

log = logging.getLogger("aegis.slack")
API = "https://slack.com/api/"
SCOPES = "channels:manage,chat:write"
VALID_S = 900
INVITE = re.compile(r"https://join\.slack\.com/t/[a-z0-9-]{1,80}/shared_invite/[A-Za-z0-9~_-]{8,200}")
GONE = {"token_revoked", "token_expired", "account_inactive", "invalid_auth", "not_authed", "channel_not_found", "is_archived", "not_in_channel"}


class SlackError(Exception):
    """A refusal. `code` is Slack's own word for it, only for the program and the log."""

    def __init__(self, code: str, text: str = "Slack refused this. Try again."):
        super().__init__(text)
        self.code = code


def app() -> tuple[str, str, str] | None:
    """Client id, secret, and the page Slack sends people back to."""
    cid, secret = (os.environ.get(n, "").strip() for n in ("AEGIS_SLACK_CLIENT_ID", "AEGIS_SLACK_CLIENT_SECRET"))
    web = mail.web_address()
    return (cid, secret, f"{web}/slack/connected") if cid and secret and web else None


def _need() -> tuple[str, str, str]:
    a = app()
    if not a:
        raise SlackError("not_set_up", "The Slack button is not set up on this server.")
    return a


def _sign(secret: str, text: str) -> str:
    return hmac.new(secret.encode(), f"aegis-slack-state:{text}".encode(), hashlib.sha256).hexdigest()


def start(org_id: str, user_id: str | None) -> str:
    """The address of Slack's own page where the person allows AEGIS. The signed state ties the answer to this person and company."""
    cid, secret, back = _need()
    text = f"{org_id}.{user_id or ''}.{int(time.time()) + VALID_S}"
    return "https://slack.com/oauth/v2/authorize?" + urlencode({"client_id": cid, "scope": SCOPES, "redirect_uri": back, "state": f"{text}.{_sign(secret, text)}"})


def check_state(state: str, org_id: str, user_id: str | None) -> None:
    text, _, sig = state.rpartition(".")
    parts = text.split(".")
    good = hmac.compare_digest(sig.encode(), _sign(_need()[1], text).encode())
    if not good or len(parts) != 3 or parts[:2] != [org_id, user_id or ""] or int(parts[2]) < time.time():
        raise SlackError("bad_state", "This Slack request is too old or belongs to someone else. Choose Connect Slack again.")


def _box() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"aegis-slack-token:" + _need()[1].encode()).digest()))


def _call(method: str, token: str | None = None, body: dict | None = None, *, form: dict | None = None, basic: tuple[str, str] | None = None) -> dict:
    try:
        r = httpx.post(API + method, json=body, data=form, auth=basic, headers={"authorization": f"Bearer {token}"} if token else None, timeout=10)
        d = r.json()
    except (httpx.HTTPError, ValueError) as e:
        log.warning("slack %s failed: %s", method, type(e).__name__)
        raise SlackError("unreachable", "Slack could not be reached. Try again in a minute.") from None
    if not isinstance(d, dict) or d.get("ok") is not True:
        code = str(d.get("error") if isinstance(d, dict) else "")
        code = code if re.fullmatch(r"[a-z_]{1,60}", code) else "unknown"
        log.warning("slack %s refused: %s", method, code)
        raise SlackError(code)
    return d


def _names(company: str):
    yield "aegis-alerts"
    slug = re.sub(r"[^a-z0-9]+", "-", company.lower()).strip("-")[:40]
    if slug:
        yield f"aegis-alerts-{slug}"
    yield f"aegis-alerts-{secrets.token_hex(3)}"


def _make_channel(token: str, company: str) -> tuple[str, str]:
    """A name that exists already may belong to other people (or another company), so it is never used: the next name is tried."""
    for name in _names(company):
        try:
            c = _call("conversations.create", token, {"name": name})["channel"]
            return str(c["id"]), str(c["name"])
        except SlackError as e:
            if e.code != "name_taken":
                raise SlackError(e.code, "Your Slack does not let AEGIS create a channel. Ask a Slack admin to allow it, or paste a webhook address instead." if e.code in ("restricted_action", "no_permission", "missing_scope") else str(e)) from None
    raise SlackError("name_taken")


def _text(head: str, lines: list[str], to: str | None) -> dict:
    from .alerts import message
    return message(head, lines, to)


def finish(org_id: str, company: str, code: str, who: str) -> dict:
    """After the person allowed AEGIS: get the key, make or reuse the channel, add the person, say hello, store."""
    cid, secret, back = _need()
    d = _call("oauth.v2.access", form={"code": code, "redirect_uri": back}, basic=(cid, secret))
    token, team, person = d.get("access_token"), d.get("team") or {}, (d.get("authed_user") or {}).get("id")
    if not (isinstance(token, str) and token and team.get("id")) or not set(SCOPES.split(",")) <= set(str(d.get("scope", "")).split(",")):
        raise SlackError("incomplete", "Slack did not give AEGIS the rights it needs. Choose Connect Slack again and allow both.")
    hello = _text(f"AEGIS is connected to {company}", ["Critical and high incidents of this company appear here. Invite your engineers to this channel."], None)
    with db.read() as conn:
        old = conn.execute("SELECT team_id,channel_id,channel_name FROM slack_connections WHERE org_id=%s", (org_id,)).fetchone()
    channel = None
    if old and old["team_id"] == team["id"]:
        try:
            _call("chat.postMessage", token, {"channel": old["channel_id"], **hello})
            channel = old["channel_id"], old["channel_name"]
        except SlackError:
            pass  # deleted or archived meanwhile
    if not channel:
        channel = _make_channel(token, company)
        for method, body in (("conversations.invite", {"channel": channel[0], "users": person}), ("chat.postMessage", {"channel": channel[0], **hello})):
            try:
                _call(method, token, body)
            except SlackError:
                pass  # the channel is there; the test alert shows whether messages arrive
    with db.connect() as conn:
        conn.execute(
            """INSERT INTO slack_connections (org_id,team_id,team_name,channel_id,channel_name,token,connected_by) VALUES (%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (org_id) DO UPDATE SET team_id=excluded.team_id, team_name=excluded.team_name, channel_id=excluded.channel_id, channel_name=excluded.channel_name,
               token=excluded.token, connected_by=excluded.connected_by, connected_at=now()""",
            (org_id, team["id"], str(team.get("name") or "Slack")[:80], *channel, _box().encrypt(token.encode()).decode(), who))
        if old and old["team_id"] != team["id"]:  # the join link leads to the other Slack
            conn.execute("UPDATE alert_settings SET slack_invite=NULL, slack_invite_at=NULL WHERE org_id=%s", (org_id,))
        conn.execute("UPDATE alert_settings SET slack_url=NULL WHERE org_id=%s", (org_id,))  # one place only, or every alert would come twice
        repo.add_audit(conn, org_id, None, "alerts_changed", f"Slack connected for alerts: channel {channel[1]}", actor=who)
    return {"channel": channel[1], "team": str(team.get("name") or "Slack")[:80], "link": link(team["id"], channel[0])}


def link(team: str, channel: str) -> str:
    """Opens the channel. It works for people who are in that Slack already; it lets nobody else in."""
    return "https://slack.com/app_redirect?" + urlencode({"channel": channel, "team": team})


def group(conn, org_id: str) -> dict | None:
    r = conn.execute("SELECT team_id,team_name,channel_id,channel_name FROM slack_connections WHERE org_id=%s AND token IS NOT NULL", (org_id,)).fetchone()
    return {"channel": r["channel_name"], "team": r["team_name"], "link": link(r["team_id"], r["channel_id"])} if r else None


def invite(conn, org_id: str) -> dict | None:
    """The link that the owner made in Slack: with it, people join the company's Slack who are not in it yet."""
    r = conn.execute("SELECT slack_invite,slack_invite_at FROM alert_settings WHERE org_id=%s AND slack_invite IS NOT NULL", (org_id,)).fetchone()
    return {"link": r["slack_invite"], "at": r["slack_invite_at"].isoformat()} if r else None


def post(org_id: str, head: str, lines: list[str], to: str | None = None) -> tuple[bool, str] | None:
    """None: this company has not used the button."""
    with db.read() as conn:
        r = conn.execute("SELECT channel_id,token FROM slack_connections WHERE org_id=%s AND token IS NOT NULL", (org_id,)).fetchone()
    if not r:
        return None
    try:
        _call("chat.postMessage", _box().decrypt(r["token"].encode()).decode(), {"channel": r["channel_id"], **_text(head, lines, to)})
        return True, "Sent to Slack."
    except InvalidToken:  # the secret of the Slack app was changed
        code = "invalid_auth"
    except SlackError as e:
        code = e.code
        if code not in GONE:
            return False, str(e)
    with db.connect() as conn:  # so that the page does not go on saying "Connected"
        if conn.execute("UPDATE slack_connections SET token=NULL WHERE org_id=%s AND token=%s RETURNING 1", (org_id, r["token"])).fetchone():
            repo.add_audit(conn, org_id, None, "alerts_changed", "Slack disconnected: it no longer accepts messages from AEGIS", actor="AEGIS")
    return False, "Slack no longer accepts messages from AEGIS. Connect Slack again."
