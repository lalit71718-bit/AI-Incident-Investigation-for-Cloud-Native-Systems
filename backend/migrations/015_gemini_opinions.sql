-- Second opinions of Gemini about saved investigations. Additive only: one new table, no existing table, column or row is touched.
-- Going back: normally just run the earlier version, it ignores this. Removing it by hand: rollback/015_remove.sql.
-- For some hours it had the number 013 on a branch, so a computer of the team may have the table already. Then nothing happens here.

-- One row for each time a person asked, also when Gemini gave no answer. It decides nothing: diagnosis, approval and remediation never read it.
CREATE TABLE IF NOT EXISTS gemini_opinions (
  id               uuid PRIMARY KEY,
  investigation_id uuid NOT NULL,
  incident_id      text NOT NULL,
  org_id           uuid NOT NULL,
  snapshot_sha256  text NOT NULL,          -- the saved evidence that was sent
  prompt_version   text NOT NULL,
  prompt_sha256    text NOT NULL,
  model            text NOT NULL,          -- what was asked for
  served_model     text,                   -- what Google says has answered
  state            text NOT NULL CHECK (state IN ('answered','unusable','failed')),
  content          jsonb NOT NULL,         -- the checked answer, or why there is none; what was sent and left out
  model_calls      integer NOT NULL CHECK (model_calls >= 0),
  tokens_in        integer,
  tokens_out       integer,
  latency_ms       integer NOT NULL,
  asked_by         text NOT NULL,
  created_at       timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (investigation_id, incident_id, org_id) REFERENCES investigations (id, incident_id, org_id),
  CONSTRAINT gemini_opinion_size CHECK (octet_length(content::text) <= 65536)
);
CREATE INDEX IF NOT EXISTS gemini_opinions_run ON gemini_opinions (org_id, investigation_id, created_at);
CREATE INDEX IF NOT EXISTS gemini_opinions_day ON gemini_opinions (created_at);

CREATE OR REPLACE FUNCTION gemini_opinions_guard() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'opinions cannot be changed or deleted';
END;
$$ LANGUAGE plpgsql;
CREATE OR REPLACE TRIGGER gemini_opinions_no_change BEFORE UPDATE OR DELETE ON gemini_opinions FOR EACH ROW EXECUTE FUNCTION gemini_opinions_guard();
CREATE OR REPLACE TRIGGER gemini_opinions_no_truncate BEFORE TRUNCATE ON gemini_opinions FOR EACH STATEMENT EXECUTE FUNCTION gemini_opinions_guard();
