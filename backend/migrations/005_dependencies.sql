-- Who called whom in the incident window: [{"from","to","calls","errors","maxMs"}]. Empty for incidents collected before this existed.
ALTER TABLE incidents ADD COLUMN IF NOT EXISTS dependencies jsonb NOT NULL DEFAULT '[]'::jsonb;
