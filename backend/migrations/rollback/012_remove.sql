-- Removes migration 012. Never run by AEGIS itself: only by hand, after a backup, with every server stopped. Run it before 011_remove.sql or 010_remove.sql;
-- while these tables exist, 010_remove.sql stops with an error and changes nothing.
-- It DELETES all remediation requests, the execution history and the recovery checks. Incidents, investigations, snapshots, telemetry and the
-- audit log stay, with its entries about remediations. A later start of this version applies 012 again; the deleted data comes back only from the backup.
BEGIN;
DROP TABLE remediation_verifications, remediation_runs, remediation_requests;
DROP FUNCTION remediation_verifications_guard(), remediation_runs_guard(), remediation_requests_guard();
DELETE FROM schema_migrations WHERE version = '012_remediation.sql';
COMMIT;
