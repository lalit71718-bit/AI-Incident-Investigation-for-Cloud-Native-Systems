-- "Connect Slack": the channel that AEGIS made in a company's own Slack. Only a new table: nothing that exists is changed.
CREATE TABLE slack_connections (
  org_id       uuid PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
  team_id      text NOT NULL,
  team_name    text NOT NULL,
  channel_id   text NOT NULL,
  channel_name text NOT NULL,
  token        text,                    -- encrypted (slack.py). NULL: disconnected; the channel is used again when the same Slack is connected again
  connected_by text NOT NULL,
  connected_at timestamptz NOT NULL DEFAULT now()
);
