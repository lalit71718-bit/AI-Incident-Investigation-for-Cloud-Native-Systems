-- Removes migration 017. Never run by AEGIS itself: only by hand, after a backup, with every server stopped.
-- It DELETES the saved join links. Slack itself does not change.
BEGIN;
ALTER TABLE alert_settings DROP COLUMN slack_invite, DROP COLUMN slack_invite_at;
DELETE FROM schema_migrations WHERE version = '017_slack_invite.sql';
COMMIT;
