-- Removes migration 015. Never run by AEGIS itself: only by hand, after a backup, with every server stopped.
-- It DELETES all second opinions of Gemini. Incidents, investigations, snapshots, decisions, remediations and the audit log stay, with its entries
-- about opinions. A later start of this version applies 015 again; the deleted opinions come back only from the backup.
BEGIN;
DROP TABLE gemini_opinions;
DROP FUNCTION gemini_opinions_guard();
DELETE FROM schema_migrations WHERE version IN ('015_gemini_opinions.sql', '013_gemini_opinions.sql');
COMMIT;
