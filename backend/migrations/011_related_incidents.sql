-- Stage 2.2: related incidents. Extends the table incident_links of migration 010, which no released version has written to.
-- Going back: the version before ignores the new columns. Removing it by hand: rollback/011_remove.sql.

ALTER TABLE incident_links
  -- duplicate: the same event reported twice. shared cause: the same suspected cause, but separate incidents. similar: the same service with a similar pattern.
  ADD COLUMN relation        text NOT NULL,
  ADD COLUMN points          smallint NOT NULL,          -- likeness, 0 to 100. Not a probability
  ADD COLUMN investigation_a uuid NOT NULL,              -- the two runs whose saved evidence was compared
  ADD COLUMN investigation_b uuid NOT NULL,
  ADD COLUMN revision        integer NOT NULL DEFAULT 1, -- a decision names the revision that the person saw
  ADD COLUMN rejections      jsonb NOT NULL DEFAULT '[]',-- what was rejected before, so that it is not suggested again
  DROP CONSTRAINT incident_links_state_check,
  ADD CONSTRAINT incident_links_state_check CHECK (state IN ('suggested','accepted','rejected','withdrawn')),
  ADD CONSTRAINT incident_links_relation CHECK ((kind = 'duplicate' AND relation = 'duplicate') OR (kind = 'similar' AND relation IN ('shared cause','similar'))),
  ADD CONSTRAINT incident_links_points CHECK (points BETWEEN 65 AND 100),
  DROP CONSTRAINT incident_links_decided,
  ADD CONSTRAINT incident_links_decided CHECK (num_nonnulls(decided_by, decided_at) = CASE WHEN state IN ('accepted','rejected') THEN 2 ELSE 0 END),
  -- The database itself refuses evidence of another company or of another incident, and a run without saved evidence.
  ADD CONSTRAINT incident_links_run_a FOREIGN KEY (investigation_a, incident_a, org_id) REFERENCES investigations (id, incident_id, org_id),
  ADD CONSTRAINT incident_links_run_b FOREIGN KEY (investigation_b, incident_b, org_id) REFERENCES investigations (id, incident_id, org_id),
  ADD CONSTRAINT incident_links_snapshot_a FOREIGN KEY (investigation_a) REFERENCES investigation_snapshots (investigation_id),
  ADD CONSTRAINT incident_links_snapshot_b FOREIGN KEY (investigation_b) REFERENCES investigation_snapshots (investigation_id);

CREATE FUNCTION incident_links_guard() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.state <> 'suggested' THEN
      RAISE EXCEPTION 'a relationship starts as a suggestion; a person decides later';
    END IF;
    RETURN NEW;
  END IF;
  IF TG_OP <> 'UPDATE' THEN
    RAISE EXCEPTION 'related incidents cannot be deleted';
  END IF;
  IF (NEW.id, NEW.org_id, NEW.incident_a, NEW.incident_b, NEW.created_at) IS DISTINCT FROM (OLD.id, OLD.org_id, OLD.incident_a, OLD.incident_b, OLD.created_at) THEN
    RAISE EXCEPTION 'a relationship always belongs to the same two incidents';
  END IF;
  IF NEW.revision <> OLD.revision + 1 THEN
    RAISE EXCEPTION 'the relationship was changed by somebody else';
  END IF;
  IF OLD.state IN ('accepted','rejected') AND NEW.state <> 'suggested' THEN
    RAISE EXCEPTION 'a decided relationship must be reopened first';
  END IF;
  IF NEW.state IN ('accepted','rejected') AND (OLD.state <> 'suggested' OR
     (NEW.kind, NEW.relation, NEW.points, NEW.investigation_a, NEW.investigation_b, NEW.reasons) IS DISTINCT FROM (OLD.kind, OLD.relation, OLD.points, OLD.investigation_a, OLD.investigation_b, OLD.reasons)) THEN
    RAISE EXCEPTION 'only an open suggestion can be decided, exactly as it was shown';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER incident_links_rules BEFORE INSERT OR UPDATE OR DELETE ON incident_links FOR EACH ROW EXECUTE FUNCTION incident_links_guard();
CREATE TRIGGER incident_links_no_truncate BEFORE TRUNCATE ON incident_links FOR EACH STATEMENT EXECUTE FUNCTION incident_links_guard();
