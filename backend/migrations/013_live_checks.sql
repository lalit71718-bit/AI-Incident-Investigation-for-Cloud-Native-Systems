-- Live checks (AEGIS opens a company's public address every minute), alerts by email and Slack, and who is working on an incident.
-- Only new tables: nothing that exists is changed.
CREATE TABLE live_checks (
  id          uuid PRIMARY KEY,
  org_id      uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  name        text NOT NULL,
  url         text NOT NULL,
  state       text NOT NULL DEFAULT 'up' CHECK (state IN ('up','down')),  -- written only when it changes, so that the checks do not keep the database awake
  changed_at  timestamptz,
  incident_id text REFERENCES incidents(id),                              -- the newest incident opened by this check
  opened_at   timestamptz,
  created_by  text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, url)
);

CREATE TABLE alert_settings (
  org_id     uuid PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
  email_on   boolean NOT NULL DEFAULT true,
  slack_url  text,                                                        -- a secret: whoever has it can post to the channel. Never sent to the page
  updated_by text NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE alert_mutes (                                                -- people who want no alert emails from this company
  org_id  uuid NOT NULL,
  user_id uuid NOT NULL,
  PRIMARY KEY (org_id, user_id),
  FOREIGN KEY (org_id, user_id) REFERENCES memberships(org_id, user_id) ON DELETE CASCADE
);

CREATE TABLE incident_acks (                                              -- "I'm on it": the first person counts
  incident_id text PRIMARY KEY REFERENCES incidents(id),
  org_id      uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  who         text NOT NULL,
  at          timestamptz NOT NULL DEFAULT now()
);
