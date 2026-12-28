-- Removes migration 013. Never run by AEGIS itself: only by hand, after a backup, with every server stopped.
-- It DELETES the live checks, the alert settings (with the Slack addresses) and who was working on an incident. The incidents that the checks opened stay.
BEGIN;
DROP TABLE incident_acks, alert_mutes, alert_settings, live_checks;
DELETE FROM schema_migrations WHERE version = '013_live_checks.sql';
COMMIT;
