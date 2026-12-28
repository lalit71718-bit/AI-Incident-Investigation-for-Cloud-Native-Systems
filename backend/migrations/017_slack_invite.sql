-- The link with which the people of a company join its Slack. The owner makes it in Slack and saves it here. Only two new empty columns.
ALTER TABLE alert_settings
  ADD COLUMN slack_invite    text,          -- whoever has it can join that Slack: shown only to members of the company, never logged
  ADD COLUMN slack_invite_at timestamptz;   -- when it was saved: Slack usually ends such a link after 30 days
