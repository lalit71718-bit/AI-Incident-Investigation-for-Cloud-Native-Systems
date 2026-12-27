-- Stage 2.1: telemetry that arrives continuously. Additive only: no existing table is changed. telemetry_items (evidence of one incident) stays as it is.

-- One private key per sender. The key decides the company, the environment and the kind of source; they never change afterwards.
CREATE TABLE telemetry_connections (
  id          uuid PRIMARY KEY,
  org_id      uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  name        text NOT NULL,
  environment text NOT NULL,
  data_class  text NOT NULL CHECK (data_class IN ('live','synthetic','historical')),
  token_hash  text NOT NULL UNIQUE,   -- SHA-256; the key itself is shown once and never stored
  token_hint  text NOT NULL,          -- last 4 characters, to recognise a key
  created_by  text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  revoked_at  timestamptz,
  UNIQUE (id, org_id, environment, data_class)
);
CREATE INDEX telemetry_connections_org ON telemetry_connections (org_id, created_at);

-- The common form of every log line, metric point and span. raw and resource hold what was received; the other columns are derived from it.
CREATE TABLE telemetry_records (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id         uuid NOT NULL,
  connection_id  uuid NOT NULL,
  environment    text NOT NULL,
  data_class     text NOT NULL,
  kind           text NOT NULL CHECK (kind IN ('log','metric','span')),
  service        text NOT NULL,
  ts             timestamptz NOT NULL,                -- when it happened, UTC
  received_at    timestamptz NOT NULL DEFAULT now(),
  trace_id       text CHECK (trace_id ~ '^[0-9a-f]{32}$'),
  span_id        text CHECK (span_id ~ '^[0-9a-f]{16}$'),
  parent_span_id text CHECK (parent_span_id ~ '^[0-9a-f]{16}$'),
  name           text NOT NULL DEFAULT '',            -- metric or span name
  body           text NOT NULL DEFAULT '',            -- log text, redacted
  severity       text,                                -- logs: DEBUG, INFO, WARNING, ERROR, CRITICAL or UNSET
  status         text,                                -- spans: unset, ok or error
  value          double precision,                    -- metrics
  duration_ms    double precision,                    -- spans
  series         text,                                -- metrics: which series the point belongs to
  detail         jsonb,                               -- histogram and summary points
  attributes     jsonb NOT NULL DEFAULT '{}'::jsonb,  -- redacted
  issues         text[] NOT NULL DEFAULT '{}',        -- what had to be filled in or repaired
  resource       jsonb NOT NULL,
  raw            jsonb NOT NULL,
  fingerprint    uuid NOT NULL,
  -- The database itself refuses a record whose company, environment or kind of source differs from its connection.
  FOREIGN KEY (connection_id, org_id, environment, data_class)
    REFERENCES telemetry_connections (id, org_id, environment, data_class) ON DELETE CASCADE,
  UNIQUE (connection_id, fingerprint)
);
CREATE INDEX telemetry_records_time ON telemetry_records (org_id, kind, ts DESC, id DESC);
CREATE INDEX telemetry_records_trace ON telemetry_records (org_id, trace_id) WHERE trace_id IS NOT NULL;
CREATE INDEX telemetry_records_metric ON telemetry_records (org_id, name, ts DESC) WHERE kind = 'metric';
CREATE INDEX telemetry_records_age ON telemetry_records (received_at);

CREATE FUNCTION telemetry_evidence_immutable() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'received telemetry cannot be changed';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER telemetry_records_no_update BEFORE UPDATE ON telemetry_records FOR EACH ROW EXECUTE FUNCTION telemetry_evidence_immutable();

-- The known metric series. A limit per connection stops labels with endless values (user ids, addresses).
CREATE TABLE telemetry_series (
  connection_id uuid NOT NULL REFERENCES telemetry_connections(id) ON DELETE CASCADE,
  series        text NOT NULL,
  org_id        uuid NOT NULL,
  service       text NOT NULL,
  name          text NOT NULL,
  type          text NOT NULL,      -- gauge, counter, delta, histogram, histogram_delta or summary
  unit          text NOT NULL,
  labels        jsonb NOT NULL,
  last_seen     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (connection_id, series)
);
CREATE INDEX telemetry_series_org ON telemetry_series (org_id, name);

-- What arrived, per sender, service and kind.
CREATE TABLE telemetry_sources (
  connection_id    uuid NOT NULL REFERENCES telemetry_connections(id) ON DELETE CASCADE,
  service          text NOT NULL,
  kind             text NOT NULL,
  org_id           uuid NOT NULL,
  accepted         bigint NOT NULL DEFAULT 0,
  duplicates       bigint NOT NULL DEFAULT 0,
  last_received_at timestamptz NOT NULL DEFAULT now(),
  last_event_at    timestamptz,
  PRIMARY KEY (connection_id, service, kind)
);
CREATE INDEX telemetry_sources_org ON telemetry_sources (org_id);

-- What was refused, counted per hour and reason, with one redacted example.
CREATE TABLE telemetry_failures (
  connection_id uuid NOT NULL REFERENCES telemetry_connections(id) ON DELETE CASCADE,
  hour          timestamptz NOT NULL,
  kind          text NOT NULL,
  reason        text NOT NULL,
  org_id        uuid NOT NULL,
  count         bigint NOT NULL,
  sample        text NOT NULL DEFAULT '',
  last_at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (connection_id, hour, kind, reason)
);
CREATE INDEX telemetry_failures_org ON telemetry_failures (org_id, hour DESC);
