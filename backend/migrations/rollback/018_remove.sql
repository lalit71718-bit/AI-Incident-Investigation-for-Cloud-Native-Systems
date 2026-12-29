-- Removes migration 018. Never run by AEGIS itself: only by hand, after a backup, with every server stopped.
-- Every closed company is open again afterwards, with its checks, keys and alerts.
BEGIN;
ALTER TABLE organizations DROP COLUMN closed_at;
DELETE FROM schema_migrations WHERE version = '018_close_company.sql';
COMMIT;
