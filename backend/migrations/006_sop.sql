-- The seven SOP checks of each run, with what they found.
ALTER TABLE investigations ADD COLUMN IF NOT EXISTS sop jsonb NOT NULL DEFAULT '[]'::jsonb;
