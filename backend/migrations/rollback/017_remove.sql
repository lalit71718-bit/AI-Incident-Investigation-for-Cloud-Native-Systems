-- Removes migration 017. Never run by AEGIS itself: only by hand, after a backup, with every server stopped.
-- It DELETES the pasted Slack invite links. The Slack connections stay.
BEGIN;
ALTER TABLE slack_connections DROP COLUMN invite;
DELETE FROM schema_migrations WHERE version = '017_slack_invite.sql';
COMMIT;
