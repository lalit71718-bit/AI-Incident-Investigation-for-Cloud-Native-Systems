-- Removes migration 011. Never run by AEGIS itself: only by hand, after a backup, with every server stopped.
-- It DELETES the suggestions that were withdrawn, and for all others the points, the compared runs and the remembered rejections.
-- Incidents, investigations, snapshots and the audit log stay. A later start applies migration 011 again only while incident_links is empty.
BEGIN;
DROP TRIGGER incident_links_rules ON incident_links;
DROP TRIGGER incident_links_no_truncate ON incident_links;
DROP FUNCTION incident_links_guard();
DELETE FROM incident_links WHERE state = 'withdrawn';
ALTER TABLE incident_links
  DROP CONSTRAINT incident_links_state_check, DROP CONSTRAINT incident_links_relation, DROP CONSTRAINT incident_links_points, DROP CONSTRAINT incident_links_decided,
  DROP CONSTRAINT incident_links_run_a, DROP CONSTRAINT incident_links_run_b, DROP CONSTRAINT incident_links_snapshot_a, DROP CONSTRAINT incident_links_snapshot_b,
  DROP COLUMN relation, DROP COLUMN points, DROP COLUMN investigation_a, DROP COLUMN investigation_b, DROP COLUMN revision, DROP COLUMN rejections,
  ADD CONSTRAINT incident_links_state_check CHECK (state IN ('suggested','accepted','rejected')),
  ADD CONSTRAINT incident_links_decided CHECK (state = 'suggested' OR (decided_by IS NOT NULL AND decided_at IS NOT NULL));
DELETE FROM schema_migrations WHERE version = '011_related_incidents.sql';
COMMIT;
