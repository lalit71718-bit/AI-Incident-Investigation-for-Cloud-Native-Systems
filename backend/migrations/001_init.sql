CREATE TABLE incidents (
  id          text PRIMARY KEY,
  title       text NOT NULL,
  time_window text NOT NULL,
  alerts      jsonb NOT NULL,
  note        text NOT NULL DEFAULT '',
  source      text NOT NULL CHECK (source IN ('fixture','collected','submitted')),
  ground_truth jsonb,          -- only for collected harness runs; never sent to the analyzer or the browser
  provenance  jsonb NOT NULL DEFAULT '{}'::jsonb,  -- where the telemetry came from (team-generated only)
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE telemetry_items (
  incident_id text NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
  id          text NOT NULL,
  kind        text NOT NULL CHECK (kind IN ('log','metric','span','event')),
  service     text NOT NULL,
  ts          text NOT NULL,
  text        text NOT NULL,
  value       double precision,
  seq         int NOT NULL,   -- original order within the incident
  PRIMARY KEY (incident_id, id)
);

CREATE TABLE investigations (
  id           uuid PRIMARY KEY,
  incident_id  text NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
  mode         text NOT NULL,
  model        text,
  note         text,
  redactions   int NOT NULL,
  tokens_approx int NOT NULL,
  tokens_in    int,
  tokens_out   int,
  retries      int NOT NULL DEFAULT 0,
  latency_ms   int NOT NULL,
  steps        jsonb NOT NULL,
  hypotheses   jsonb NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE decisions (
  id              uuid PRIMARY KEY,
  incident_id     text NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
  investigation_id uuid REFERENCES investigations(id),
  action          text NOT NULL CHECK (action IN ('confirm','reject','correct','approve','block')),
  hypothesis_index int,
  correction      jsonb,
  detail          text NOT NULL,
  actor           text NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now()
);

-- Append-only record of everything: runs, decisions, recovery checks.
CREATE TABLE audit_log (
  id          uuid PRIMARY KEY,
  incident_id text REFERENCES incidents(id) ON DELETE CASCADE,
  action      text NOT NULL,
  detail      text NOT NULL,
  actor       text NOT NULL,
  hypothesis_index int,
  correction  jsonb,
  created_at  timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX audit_incident_idx ON audit_log (incident_id, created_at);

CREATE FUNCTION audit_log_immutable() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'audit_log is append-only';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER audit_log_no_update BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_log_immutable();

CREATE TABLE eval_runs (
  id         uuid PRIMARY KEY,
  at         timestamptz NOT NULL DEFAULT now(),
  model      text,
  scored     int NOT NULL,
  results    jsonb NOT NULL
);
