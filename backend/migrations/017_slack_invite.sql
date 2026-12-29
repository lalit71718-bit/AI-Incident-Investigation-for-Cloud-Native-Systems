-- The invite link of the company's own Slack, pasted by an owner or admin, so that new members can join without knowing a workspace name. Only a new empty column.
ALTER TABLE slack_connections ADD COLUMN invite text;  -- shown to the members of the company only; Slack ends such a link after some time
