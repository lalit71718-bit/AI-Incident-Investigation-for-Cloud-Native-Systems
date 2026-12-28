-- Automatic detection (AEGIS watches the telemetry of a company and opens an incident by itself) and code changes from GitHub.
-- Only new tables: nothing that exists is changed.
CREATE TABLE detections (                                                 -- one row per environment that ever had trouble or was switched off
  org_id      uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  environment text NOT NULL,
  data_class  text NOT NULL CHECK (data_class IN ('live','synthetic')),   -- old test data is never watched
  watch       boolean NOT NULL DEFAULT true,
  incident_id text REFERENCES incidents(id),                              -- the newest incident opened by the detection
  signs       text[] NOT NULL DEFAULT '{}',                               -- what was wrong, as "service|kind"
  opened_at   timestamptz,
  ended_at    timestamptz,                                                -- NULL while the trouble goes on
  PRIMARY KEY (org_id, environment, data_class)
);

CREATE TABLE code_sources (                                               -- one GitHub repository that reports its changes
  id         uuid PRIMARY KEY,
  org_id     uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  repo       text,                                                        -- known after the first message
  secret     text NOT NULL,                                               -- signs the messages. GitHub's method needs it readable; it only allows reporting changes. Shown once
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  last_at    timestamptz,
  UNIQUE (id, org_id)
);
CREATE INDEX code_sources_org ON code_sources (org_id, created_at);

CREATE TABLE code_changes (                                               -- one push to the main branch. Names of files, never their content
  id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id    uuid NOT NULL,
  source_id uuid NOT NULL,
  at        timestamptz NOT NULL DEFAULT now(),                           -- when AEGIS heard of it
  repo      text NOT NULL,
  sha       text NOT NULL,
  author    text NOT NULL,
  message   text NOT NULL,                                                -- first line, redacted
  commits   int NOT NULL,
  files     text[] NOT NULL,
  files_all int NOT NULL,
  url       text,
  FOREIGN KEY (source_id, org_id) REFERENCES code_sources(id, org_id) ON DELETE CASCADE,
  UNIQUE (source_id, sha)
);
CREATE INDEX code_changes_time ON code_changes (org_id, at DESC);
