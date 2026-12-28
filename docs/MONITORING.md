# Live checks and alerts

AEGIS opens the public addresses of a company as a visitor would. When one stops answering it opens an incident, takes a first look with fixed rules (no AI model) and tells the team. No code, password or Git account is needed.

## Live checks

- Every address is opened once a minute. A status below 400 within 10 seconds is a good answer; redirects are not followed and the page itself is not read.
- Three failures in a row open one critical incident. Two good answers in a row end the trouble. If it fails again within an hour, the same incident is used and nobody is alarmed again.
- Before an incident is opened, AEGIS checks its own connection, so that a fault of AEGIS alarms nobody.
- At most 5 addresses per company and 200 in all. Ports 80 and 443 only, IPv4 only.
- An address must be public. It is resolved for every check and the connection goes to exactly the address that was checked, so it cannot be used to reach a private network.

## Alerts

- Sent for critical and high incidents, whether a live check, a person or Alertmanager reported them.
- **Email:** owners, admins, managers and SREs, at most 20 people per incident. The company can switch emails off; each person can stop their own. At most `AEGIS_ALERT_MAIL_PER_DAY` (150) for all companies, counted since the server started.
- **Slack:** one channel per company, in the company's own Slack. An owner or admin chooses **Connect Slack** and allows AEGIS; AEGIS makes the channel `aegis-alerts` (or `aegis-alerts-[company]` if the name is taken), adds that person and shows everyone in the company a link to join. The link lets in only people who are in that Slack already. A company's incidents go only to its own channel.
- Without the button (see below) a webhook address can be pasted instead. It is a secret, and is stored in the database without encryption of its own.
- **I'm on it** in the Workbench shows who works on an incident, and tells Slack once.
- An alert that fails is not sent again. The reason is in the server log.

## Setting up the Connect Slack button

Once per AEGIS server. AEGIS asks for two rights: make public channels, and write messages. It cannot read messages.

1. Open <https://api.slack.com/apps>, **Create New App**, **From a manifest**, choose a workspace, and paste this as JSON (with the address of your own website):

```json
{
  "display_information": { "name": "AEGIS" },
  "features": { "bot_user": { "display_name": "AEGIS", "always_online": true } },
  "oauth_config": {
    "redirect_urls": ["https://aegis-incident-investigation.vercel.app/slack/connected"],
    "scopes": { "bot": ["channels:manage", "chat:write"] }
  },
  "settings": { "org_deploy_enabled": false, "socket_mode_enabled": false, "token_rotation_enabled": false }
}
```

2. Under **Manage Distribution**, activate public distribution. Otherwise only the workspace of step 1 can connect.
3. Under **Basic Information**, copy the Client ID and Client Secret into `AEGIS_SLACK_CLIENT_ID` and `AEGIS_SLACK_CLIENT_SECRET` on the server. `AEGIS_WEB_URL` must be set too.

- Slack's access key is stored encrypted, with a key made from the Client Secret. A new Client Secret means that every company must connect again.
- **Disconnect Slack** makes AEGIS forget the key. To take the rights away completely, remove the app AEGIS in Slack as well.
- If the app is removed or the channel is deleted in Slack, the page shows "Not connected" after the next alert. Emails go on.

## Limits

- **While the server sleeps nothing is checked.** A free Render server sleeps when nobody uses it. For real monitoring it must always be on. The page shows the time of the last check.
- One server and one place: a fault that only some visitors see is not noticed, and a check that needs a login is not possible.
- A page that answers but is wrong inside counts as working. A health address that tests the database and other parts sees more.
- A live check shows *that* something is broken. The cause needs [telemetry](TELEMETRY.md).
- Two running servers would both check. The database lets only one of them open the incident.
