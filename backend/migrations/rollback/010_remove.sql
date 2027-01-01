-- Removes migration 010, and 011 which builds on it. Never run by AEGIS itself: only by hand, after a backup, with every server stopped.
-- It DELETES all snapshots, incident links, run limits, and the time and environment of incidents.
-- Incidents, investigations, decisions, the audit log and all telemetry stay. A later start of this version applies both again;
-- the deleted data does not come back, except from the backup.
BEGIN;
DROP TABLE incident_links, investigation_snapshots, run_leases, run_quota;
DROP FUNCTION snapshots_immutable();
DROP FUNCTION IF EXISTS incident_links_guard();
ALTER TABLE investigations DROP CONSTRAINT investigations_with_owner;
ALTER TABLE incidents
  DROP CONSTRAINT incidents_with_owner, DROP CONSTRAINT incidents_scope, DROP CONSTRAINT incidents_data_class,
  DROP COLUMN started_at, DROP COLUMN ended_at, DROP COLUMN environment, DROP COLUMN data_class;
DELETE FROM schema_migrations WHERE version IN ('010_investigation_intelligence.sql', '011_related_incidents.sql');
COMMIT;
