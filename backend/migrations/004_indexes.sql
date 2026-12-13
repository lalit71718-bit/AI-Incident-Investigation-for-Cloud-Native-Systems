-- Indexes for the lookups the API makes on every request. Additive only; safe to apply to a database that has data.
CREATE INDEX IF NOT EXISTS investigations_incident_idx ON investigations (incident_id, created_at DESC);
CREATE INDEX IF NOT EXISTS investigations_created_idx ON investigations (created_at);
CREATE INDEX IF NOT EXISTS decisions_incident_idx ON decisions (incident_id, created_at);
CREATE INDEX IF NOT EXISTS eval_runs_at_idx ON eval_runs (at DESC);
