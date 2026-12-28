-- Removes migration 015. Never run by AEGIS itself: only by hand, after a backup, with every server stopped.
-- It DELETES the list of code changes and the state of the automatic detection. Incidents that it opened stay.
BEGIN;
DROP TABLE code_changes;
DROP TABLE code_sources;
DROP TABLE detections;
DELETE FROM schema_migrations WHERE version = '015_detection.sql';
COMMIT;
