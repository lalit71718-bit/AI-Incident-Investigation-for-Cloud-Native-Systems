-- Removes migration 016. Never run by AEGIS itself: only by hand, after a backup, with every server stopped.
-- It DELETES the reports of the AI agent. Incidents and investigations stay.
BEGIN;
DROP TABLE ai_reports;
DELETE FROM schema_migrations WHERE version = '016_ai_agent.sql';
COMMIT;
