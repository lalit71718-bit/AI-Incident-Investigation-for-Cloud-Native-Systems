-- Stage 2.2: investigations of stored telemetry. Additive only: no existing column is changed or removed and no existing row is rewritten.
-- Going back: normally just run the earlier version, it ignores all of this. Removing it by hand: rollback/010_remove.sql.

-- Which telemetry belongs to an incident. All filled or all empty; only the end may stay open. Samples and pasted incidents stay without.
ALTER TABLE incidents
  ADD COLUMN started_at  timestamptz,
  ADD COLUMN ended_at    timestamptz,
  ADD COLUMN environment text,
  ADD COLUMN data_class  text,
  ADD CONSTRAINT incidents_data_class CHECK (data_class IN ('live','synthetic','historical')),
  ADD CONSTRAINT incidents_scope CHECK (
    num_nonnulls(started_at, ended_at, environment, data_class) = 0
    OR (num_nulls(started_at, environment, data_class, org_id) = 0 AND (ended_at IS NULL OR ended_at > started_at))),
  ADD CONSTRAINT incidents_with_owner UNIQUE (id, org_id);  -- lets other tables point to "this incident of this company"

ALTER TABLE investigations ADD CONSTRAINT investigations_with_owner UNIQUE (id, incident_id, org_id);

-- What one telemetry run saw and concluded. The text is stored exactly as it was hashed, so the checksum can always be checked again.
CREATE TABLE investigation_snapshots (
  investigation_id uuid PRIMARY KEY,
  incident_id      text NOT NULL,
  org_id           uuid NOT NULL,
  engine           text NOT NULL,
  read_at          timestamptz NOT NULL,   -- telemetry that was stored later is not in it
  content          text NOT NULL,          -- JSON: scope, windows, settings, evidence, result
  bytes            integer NOT NULL,
  sha256           text NOT NULL,
  created_at       timestamptz NOT NULL DEFAULT now(),
  -- One key for all three: the database itself refuses a snapshot whose company, incident and investigation do not belong together.
  -- No CASCADE: an incident with snapshots cannot be deleted.
  FOREIGN KEY (investigation_id, incident_id, org_id) REFERENCES investigations (id, incident_id, org_id),
  CONSTRAINT snapshot_size CHECK (bytes = octet_length(content) AND bytes BETWEEN 1 AND 262144),
  CONSTRAINT snapshot_checksum CHECK (sha256 = encode(sha256(convert_to(content, 'UTF8')), 'hex'))
);
CREATE INDEX investigation_snapshots_org ON investigation_snapshots (org_id, incident_id);

CREATE FUNCTION snapshots_immutable() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'snapshots cannot be changed or deleted';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER snapshots_no_change BEFORE UPDATE OR DELETE ON investigation_snapshots FOR EACH ROW EXECUTE FUNCTION snapshots_immutable();
CREATE TRIGGER snapshots_no_truncate BEFORE TRUNCATE ON investigation_snapshots FOR EACH STATEMENT EXECUTE FUNCTION snapshots_immutable();

-- Suggestions that two incidents belong together. One row for a pair, in a fixed order; a person decides.
CREATE TABLE incident_links (
  id         uuid PRIMARY KEY,
  org_id     uuid NOT NULL,
  incident_a text NOT NULL,
  incident_b text NOT NULL,
  kind       text NOT NULL CHECK (kind IN ('duplicate','similar')),
  reasons    jsonb NOT NULL,
  state      text NOT NULL DEFAULT 'suggested' CHECK (state IN ('suggested','accepted','rejected')),
  decided_by text,
  decided_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (incident_a, org_id) REFERENCES incidents (id, org_id) ON DELETE CASCADE,
  FOREIGN KEY (incident_b, org_id) REFERENCES incidents (id, org_id) ON DELETE CASCADE,
  CONSTRAINT incident_links_order CHECK (incident_a COLLATE "C" < incident_b COLLATE "C"),
  CONSTRAINT incident_links_decided CHECK (state = 'suggested' OR (decided_by IS NOT NULL AND decided_at IS NOT NULL)),
  UNIQUE (org_id, incident_a, incident_b)
);
CREATE INDEX incident_links_b ON incident_links (org_id, incident_b);

-- Limits shared by all servers. They hold no telemetry.
CREATE TABLE run_leases (                  -- which incident is being investigated right now
  incident_id text PRIMARY KEY,
  org_id      uuid NOT NULL,
  token       uuid NOT NULL,               -- only the run that holds it can save or release
  acquired_at timestamptz NOT NULL,
  expires_at  timestamptz NOT NULL,
  FOREIGN KEY (incident_id, org_id) REFERENCES incidents (id, org_id) ON DELETE CASCADE
);
CREATE TABLE run_quota (                   -- when the runs of the last 60 minutes started
  org_id uuid PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
  starts timestamptz[] NOT NULL
);
