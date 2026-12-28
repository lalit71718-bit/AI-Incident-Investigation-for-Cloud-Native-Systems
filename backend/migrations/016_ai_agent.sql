-- What the AI agent wrote about an incident. Only a new table: nothing that exists is changed. The investigation with fixed rules stays as it is.
CREATE TABLE ai_reports (
  id               uuid PRIMARY KEY,
  org_id           uuid NOT NULL,
  incident_id      text NOT NULL,
  investigation_id uuid NOT NULL,                                          -- the saved evidence that the agent read
  state            text NOT NULL DEFAULT 'running' CHECK (state IN ('running','done','failed')),
  asked_by         text NOT NULL,
  model            text NOT NULL,
  report           jsonb,                                                  -- checked by code before it is saved
  problem          text,                                                   -- why there is no report
  requests         int NOT NULL DEFAULT 0,                                 -- requests to the model; they share the daily limit of the server
  calls            jsonb NOT NULL DEFAULT '[]',                            -- which model answered, and tokens
  created_at       timestamptz NOT NULL DEFAULT now(),
  finished_at      timestamptz,
  FOREIGN KEY (investigation_id, incident_id, org_id) REFERENCES investigations(id, incident_id, org_id) ON DELETE CASCADE
);
CREATE INDEX ai_reports_incident ON ai_reports (org_id, incident_id, created_at DESC);
CREATE INDEX ai_reports_day ON ai_reports (created_at);
