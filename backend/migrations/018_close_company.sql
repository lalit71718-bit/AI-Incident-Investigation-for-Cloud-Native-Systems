-- An owner can close a company: it disappears from every list and everything that runs by itself stops. Nothing is deleted, and an owner can open it again. Only a new empty column.
ALTER TABLE organizations ADD COLUMN closed_at timestamptz;  -- NULL: open
