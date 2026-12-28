-- Removes migration 014. Never run by AEGIS itself: only by hand, after a backup, with every server stopped.
-- It DELETES every company's Slack connection. The channels in Slack stay.
BEGIN;
DROP TABLE slack_connections;
DELETE FROM schema_migrations WHERE version = '014_slack.sql';
COMMIT;
