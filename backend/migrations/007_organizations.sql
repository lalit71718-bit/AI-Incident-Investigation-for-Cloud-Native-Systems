-- Companies ("organizations"), their members, invitations, and the owner of every stored record.
CREATE TABLE organizations (
  id         uuid PRIMARY KEY,
  name       text NOT NULL,
  created_by uuid REFERENCES users(id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE memberships (
  org_id     uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  user_id    uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role       text NOT NULL CHECK (role IN ('owner','admin','manager','sre','developer','auditor')),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, user_id)
);
CREATE INDEX memberships_user_idx ON memberships (user_id);

-- The link's token is stored only as a hash. A new invitation to the same address replaces the waiting one.
CREATE TABLE invitations (
  id         uuid PRIMARY KEY,
  org_id     uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  email      text NOT NULL,
  role       text NOT NULL CHECK (role IN ('owner','admin','manager','sre','developer','auditor')),
  token_hash text NOT NULL UNIQUE,
  status     text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','accepted','declined','revoked')),
  invited_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL
);
CREATE UNIQUE INDEX invitations_one_pending ON invitations (org_id, lower(email)) WHERE status = 'pending';

-- Everything stored before companies existed goes into one private workspace, owned by the oldest account (not the shared demo account, if possible).
-- The same workspace is used when login is switched off (local development).
INSERT INTO organizations (id, name) VALUES ('00000000-0000-0000-0000-000000000001', 'Original workspace');
INSERT INTO memberships (org_id, user_id, role)
  SELECT '00000000-0000-0000-0000-000000000001', id, 'owner' FROM users ORDER BY display_name = 'Demo reviewer', created_at LIMIT 1;

ALTER TABLE incidents ADD COLUMN org_id uuid REFERENCES organizations(id);
UPDATE incidents SET org_id = '00000000-0000-0000-0000-000000000001' WHERE source = 'submitted';
-- Only the built-in samples have no company. A company's incident without a company is refused by the database itself.
ALTER TABLE incidents
  ADD CONSTRAINT incidents_owner CHECK ((source = 'submitted') = (org_id IS NOT NULL));

ALTER TABLE investigations ADD COLUMN org_id uuid REFERENCES organizations(id);
UPDATE investigations SET org_id = '00000000-0000-0000-0000-000000000001';
ALTER TABLE investigations ALTER COLUMN org_id SET NOT NULL;

ALTER TABLE decisions ADD COLUMN org_id uuid REFERENCES organizations(id);
UPDATE decisions SET org_id = '00000000-0000-0000-0000-000000000001';
ALTER TABLE decisions ALTER COLUMN org_id SET NOT NULL;

-- Account events (sign-up, sign-in) belong to a person, not to a company, so org_id stays empty for them.
-- The append-only rule is lifted only for this one-time labelling, inside the migration's transaction.
ALTER TABLE audit_log ADD COLUMN org_id uuid REFERENCES organizations(id);
ALTER TABLE audit_log DISABLE TRIGGER audit_log_no_update;
UPDATE audit_log SET org_id = '00000000-0000-0000-0000-000000000001' WHERE incident_id IS NOT NULL;
ALTER TABLE audit_log ENABLE TRIGGER audit_log_no_update;
ALTER TABLE audit_log ADD CONSTRAINT audit_incident_has_owner CHECK (incident_id IS NULL OR org_id IS NOT NULL);

CREATE INDEX incidents_org_idx ON incidents (org_id, created_at);
CREATE INDEX investigations_org_idx ON investigations (org_id, incident_id, created_at DESC);
CREATE INDEX decisions_org_idx ON decisions (org_id, incident_id, created_at);
CREATE INDEX audit_org_idx ON audit_log (org_id, created_at);

-- Second line of defence behind the API checks: a record about a company's incident must belong to that same company.
CREATE FUNCTION same_company_as_incident() RETURNS trigger AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM incidents WHERE id = NEW.incident_id AND org_id IS NOT NULL AND org_id IS DISTINCT FROM NEW.org_id) THEN
    RAISE EXCEPTION 'record and incident belong to different organizations';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER investigations_same_company BEFORE INSERT OR UPDATE ON investigations FOR EACH ROW EXECUTE FUNCTION same_company_as_incident();
CREATE TRIGGER decisions_same_company BEFORE INSERT OR UPDATE ON decisions FOR EACH ROW EXECUTE FUNCTION same_company_as_incident();
CREATE TRIGGER audit_same_company BEFORE INSERT ON audit_log FOR EACH ROW EXECUTE FUNCTION same_company_as_incident();
