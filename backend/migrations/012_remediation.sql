-- Stage 3: remediation and recovery. Additive only: three new tables, no existing table is changed and no row is rewritten.
-- Going back: normally just run the earlier version, it ignores these tables. Removing them by hand: rollback/012_remove.sql, before 011 and 010.

-- One proposed action for one cause of one investigation, and what people decided about it. It keeps the recommendation exactly as the person saw it.
CREATE TABLE remediation_requests (
  id                    uuid PRIMARY KEY,
  org_id                uuid NOT NULL,
  incident_id           text NOT NULL,
  investigation_id      uuid NOT NULL,
  hypothesis_index      integer NOT NULL CHECK (hypothesis_index >= 0),
  action_id             text NOT NULL,
  target                text NOT NULL,
  environment           text NOT NULL,
  risk                  text NOT NULL CHECK (risk IN ('low','medium','high')),
  recommendation        text NOT NULL,          -- JSON: cause, evidence, why, expected effect, risks. Stored exactly as it was hashed
  recommendation_sha256 text NOT NULL,
  state                 text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','approved','rejected','executing','completed','failed','cancelled')),
  revision              integer NOT NULL DEFAULT 1,
  requested_by          text NOT NULL,
  requested_by_id       uuid NOT NULL,
  requested_at          timestamptz NOT NULL DEFAULT now(),
  decided_by            text,                   -- who approved or rejected
  decided_by_id         uuid,
  decided_at            timestamptz,
  decision_reason       text,
  approval_expires_at   timestamptz,
  cancelled_by          text,
  cancelled_at          timestamptz,
  cancel_reason         text,
  FOREIGN KEY (investigation_id, incident_id, org_id) REFERENCES investigations (id, incident_id, org_id),
  CONSTRAINT remediation_requests_owner UNIQUE (id, incident_id, org_id),
  CONSTRAINT remediation_requests_checksum CHECK (recommendation_sha256 = encode(sha256(convert_to(recommendation, 'UTF8')), 'hex')),
  CONSTRAINT remediation_requests_decided CHECK (num_nonnulls(decided_by, decided_by_id, decided_at, decision_reason) IN (0, 4)),
  CONSTRAINT remediation_requests_approval CHECK (
    (state IN ('pending') AND decided_at IS NULL) OR state = 'cancelled'
    OR (state = 'rejected' AND decided_at IS NOT NULL AND approval_expires_at IS NULL)
    OR (state IN ('approved','executing','completed','failed') AND decided_at IS NOT NULL AND approval_expires_at > decided_at)),
  CONSTRAINT remediation_requests_cancelled CHECK (num_nonnulls(cancelled_by, cancelled_at, cancel_reason) = CASE WHEN state = 'cancelled' THEN 3 ELSE 0 END)
);
CREATE INDEX remediation_requests_incident ON remediation_requests (org_id, incident_id, requested_at DESC);
CREATE INDEX remediation_requests_run ON remediation_requests (investigation_id, incident_id, org_id);
-- The same action cannot wait or run twice for one incident.
CREATE UNIQUE INDEX remediation_requests_open ON remediation_requests (org_id, incident_id, action_id, target) WHERE state IN ('pending','approved','executing');

-- Every dry run and every real execution.
CREATE TABLE remediation_runs (
  id            uuid PRIMARY KEY,
  request_id    uuid NOT NULL,
  org_id        uuid NOT NULL,
  incident_id   text NOT NULL,
  environment   text NOT NULL,
  kind          text NOT NULL CHECK (kind IN ('dry-run','execution')),
  state         text NOT NULL CHECK (state IN ('passed','blocked','running','succeeded','failed','timed-out','unknown')),
  operator      text NOT NULL,
  operator_id   uuid NOT NULL,
  started_at    timestamptz NOT NULL DEFAULT now(),
  deadline_at   timestamptz,
  ended_at      timestamptz,
  result        jsonb NOT NULL DEFAULT '{}',    -- checked conditions, and what the executor answered
  error         text,
  FOREIGN KEY (request_id, incident_id, org_id) REFERENCES remediation_requests (id, incident_id, org_id),
  CONSTRAINT remediation_runs_owner UNIQUE (id, request_id, incident_id, org_id),
  CONSTRAINT remediation_runs_kind CHECK ((kind = 'dry-run') = (state IN ('passed','blocked'))),
  CONSTRAINT remediation_runs_time CHECK ((state = 'running') = (ended_at IS NULL) AND (kind = 'dry-run' OR deadline_at > started_at))
);
CREATE INDEX remediation_runs_request ON remediation_runs (request_id, started_at);
CREATE INDEX remediation_runs_org ON remediation_runs (org_id, started_at DESC);
CREATE UNIQUE INDEX remediation_runs_once ON remediation_runs (request_id) WHERE kind = 'execution';                  -- one approval, one execution
CREATE UNIQUE INDEX remediation_runs_alone ON remediation_runs (org_id, environment) WHERE state = 'running';  -- one change at a time

-- What the telemetry showed after an execution. A later check adds a row; it never replaces an earlier one.
CREATE TABLE remediation_verifications (
  id          uuid PRIMARY KEY,
  run_id      uuid NOT NULL,
  request_id  uuid NOT NULL,
  org_id      uuid NOT NULL,
  incident_id text NOT NULL,
  verdict     text NOT NULL CHECK (verdict IN ('recovered','partially recovered','not recovered','insufficient evidence')),
  content     text NOT NULL,                    -- JSON: windows, thresholds, measured values, evidence. Stored exactly as it was hashed
  sha256      text NOT NULL,
  checked_by  text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (run_id, request_id, incident_id, org_id) REFERENCES remediation_runs (id, request_id, incident_id, org_id),
  CONSTRAINT remediation_verifications_checksum CHECK (sha256 = encode(sha256(convert_to(content, 'UTF8')), 'hex'))
);
CREATE INDEX remediation_verifications_run ON remediation_verifications (run_id, created_at);
CREATE INDEX remediation_verifications_incident ON remediation_verifications (org_id, incident_id);

-- Second line of defence behind the API: the database refuses what the workflow does not allow.
CREATE FUNCTION remediation_requests_guard() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.state <> 'pending' OR NEW.revision <> 1 THEN
      RAISE EXCEPTION 'a remediation starts as pending; a person decides later';
    END IF;
    RETURN NEW;
  END IF;
  IF TG_OP <> 'UPDATE' THEN
    RAISE EXCEPTION 'remediation requests cannot be deleted';
  END IF;
  IF (NEW.id, NEW.org_id, NEW.incident_id, NEW.investigation_id, NEW.hypothesis_index, NEW.action_id, NEW.target, NEW.environment, NEW.risk, NEW.recommendation, NEW.recommendation_sha256, NEW.requested_by, NEW.requested_by_id, NEW.requested_at)
     IS DISTINCT FROM (OLD.id, OLD.org_id, OLD.incident_id, OLD.investigation_id, OLD.hypothesis_index, OLD.action_id, OLD.target, OLD.environment, OLD.risk, OLD.recommendation, OLD.recommendation_sha256, OLD.requested_by, OLD.requested_by_id, OLD.requested_at) THEN
    RAISE EXCEPTION 'what was proposed cannot be changed';
  END IF;
  IF NEW.revision <> OLD.revision + 1 THEN
    RAISE EXCEPTION 'the remediation was changed by somebody else';
  END IF;
  IF NOT ((OLD.state = 'pending' AND NEW.state IN ('approved','rejected','cancelled')) OR (OLD.state = 'approved' AND NEW.state IN ('executing','cancelled')) OR (OLD.state = 'executing' AND NEW.state IN ('completed','failed'))) THEN
    RAISE EXCEPTION 'a remediation cannot go from % to %', OLD.state, NEW.state;
  END IF;
  IF OLD.state <> 'pending' AND (NEW.decided_by, NEW.decided_by_id, NEW.decided_at, NEW.decision_reason, NEW.approval_expires_at) IS DISTINCT FROM (OLD.decided_by, OLD.decided_by_id, OLD.decided_at, OLD.decision_reason, OLD.approval_expires_at) THEN
    RAISE EXCEPTION 'a decision cannot be changed';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER remediation_requests_rules BEFORE INSERT OR UPDATE OR DELETE ON remediation_requests FOR EACH ROW EXECUTE FUNCTION remediation_requests_guard();
CREATE TRIGGER remediation_requests_no_truncate BEFORE TRUNCATE ON remediation_requests FOR EACH STATEMENT EXECUTE FUNCTION remediation_requests_guard();

CREATE FUNCTION remediation_runs_guard() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NOT EXISTS (SELECT 1 FROM remediation_requests r WHERE r.id = NEW.request_id AND r.environment = NEW.environment) THEN
      RAISE EXCEPTION 'a run belongs to the environment of its request';
    END IF;
    IF NEW.kind = 'execution' AND (NEW.state <> 'running' OR NOT EXISTS (
         SELECT 1 FROM remediation_requests r WHERE r.id = NEW.request_id AND r.state = 'executing' AND r.approval_expires_at > now())) THEN
      RAISE EXCEPTION 'nothing is executed without a valid approval';
    END IF;
    RETURN NEW;
  END IF;
  IF TG_OP <> 'UPDATE' THEN
    RAISE EXCEPTION 'the execution history cannot be deleted';
  END IF;
  IF OLD.state <> 'running' OR NEW.state = 'running' THEN
    RAISE EXCEPTION 'a finished run cannot be changed';
  END IF;
  IF (NEW.id, NEW.request_id, NEW.org_id, NEW.incident_id, NEW.environment, NEW.kind, NEW.operator, NEW.operator_id, NEW.started_at, NEW.deadline_at)
     IS DISTINCT FROM (OLD.id, OLD.request_id, OLD.org_id, OLD.incident_id, OLD.environment, OLD.kind, OLD.operator, OLD.operator_id, OLD.started_at, OLD.deadline_at) THEN
    RAISE EXCEPTION 'who ran what and when cannot be changed';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER remediation_runs_rules BEFORE INSERT OR UPDATE OR DELETE ON remediation_runs FOR EACH ROW EXECUTE FUNCTION remediation_runs_guard();
CREATE TRIGGER remediation_runs_no_truncate BEFORE TRUNCATE ON remediation_runs FOR EACH STATEMENT EXECUTE FUNCTION remediation_runs_guard();

CREATE FUNCTION remediation_verifications_guard() RETURNS trigger AS $$
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'a recovery check cannot be changed or deleted';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM remediation_runs r WHERE r.id = NEW.run_id AND r.kind = 'execution' AND r.state <> 'running') THEN
    RAISE EXCEPTION 'recovery is checked after a finished execution';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER remediation_verifications_rules BEFORE INSERT OR UPDATE OR DELETE ON remediation_verifications FOR EACH ROW EXECUTE FUNCTION remediation_verifications_guard();
CREATE TRIGGER remediation_verifications_no_truncate BEFORE TRUNCATE ON remediation_verifications FOR EACH STATEMENT EXECUTE FUNCTION remediation_verifications_guard();
