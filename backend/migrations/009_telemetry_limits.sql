-- Stage 2.1: limits that hold. Changes telemetry tables only; no Stage 1 table is touched.

-- The size of each record, measured by the database when it is stored.
ALTER TABLE telemetry_records ADD COLUMN size_bytes integer NOT NULL DEFAULT 0;
ALTER TABLE telemetry_records DISABLE TRIGGER telemetry_records_no_update;
UPDATE telemetry_records SET size_bytes = 600 + pg_column_size(raw) + pg_column_size(resource) + pg_column_size(attributes) + coalesce(pg_column_size(detail), 0) + octet_length(body) + octet_length(name);
ALTER TABLE telemetry_records ENABLE TRIGGER telemetry_records_no_update;

-- What each company stores. Only the triggers below write here, in the same transaction as the records, so the numbers cannot drift.
CREATE TABLE telemetry_usage (
  org_id  uuid PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
  records bigint NOT NULL DEFAULT 0,
  bytes   bigint NOT NULL DEFAULT 0
);
INSERT INTO telemetry_usage (org_id, records, bytes) SELECT org_id, count(*), sum(size_bytes) FROM telemetry_records GROUP BY org_id;

CREATE FUNCTION telemetry_usage_add() RETURNS trigger AS $$
BEGIN
  INSERT INTO telemetry_usage AS u (org_id, records, bytes) SELECT org_id, count(*), sum(size_bytes) FROM added GROUP BY org_id
  ON CONFLICT (org_id) DO UPDATE SET records = u.records + EXCLUDED.records, bytes = u.bytes + EXCLUDED.bytes;
  RETURN NULL;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER telemetry_records_added AFTER INSERT ON telemetry_records REFERENCING NEW TABLE AS added FOR EACH STATEMENT EXECUTE FUNCTION telemetry_usage_add();

CREATE FUNCTION telemetry_usage_remove() RETURNS trigger AS $$
BEGIN
  UPDATE telemetry_usage u SET records = u.records - g.n, bytes = u.bytes - g.b
  FROM (SELECT org_id, count(*) AS n, sum(size_bytes) AS b FROM gone GROUP BY org_id) g WHERE u.org_id = g.org_id;
  RETURN NULL;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER telemetry_records_removed AFTER DELETE ON telemetry_records REFERENCING OLD TABLE AS gone FOR EACH STATEMENT EXECUTE FUNCTION telemetry_usage_remove();

-- When the key was last replaced, and when data last arrived (telemetry_sources forgets services that stopped long ago).
ALTER TABLE telemetry_connections ADD COLUMN key_changed_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE telemetry_connections ADD COLUMN last_received_at timestamptz;
UPDATE telemetry_connections c SET key_changed_at = created_at, last_received_at = (SELECT max(last_received_at) FROM telemetry_sources s WHERE s.connection_id = c.id);

-- telemetry_records already refuses another company's connection. The three side tables now do the same.
ALTER TABLE telemetry_connections ADD CONSTRAINT telemetry_connections_owner UNIQUE (id, org_id);
ALTER TABLE telemetry_series   DROP CONSTRAINT telemetry_series_connection_id_fkey,   ADD CONSTRAINT telemetry_series_owner   FOREIGN KEY (connection_id, org_id) REFERENCES telemetry_connections (id, org_id) ON DELETE CASCADE;
ALTER TABLE telemetry_sources  DROP CONSTRAINT telemetry_sources_connection_id_fkey,  ADD CONSTRAINT telemetry_sources_owner  FOREIGN KEY (connection_id, org_id) REFERENCES telemetry_connections (id, org_id) ON DELETE CASCADE;
ALTER TABLE telemetry_failures DROP CONSTRAINT telemetry_failures_connection_id_fkey, ADD CONSTRAINT telemetry_failures_owner FOREIGN KEY (connection_id, org_id) REFERENCES telemetry_connections (id, org_id) ON DELETE CASCADE;
