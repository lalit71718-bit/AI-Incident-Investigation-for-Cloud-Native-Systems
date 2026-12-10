-- Per-run reporting for context size, retries and failures.
ALTER TABLE investigations
  ADD COLUMN context jsonb NOT NULL DEFAULT '{}'::jsonb,   -- items in/sent, collapsed, dropped, chars before/after
  ADD COLUMN failed boolean NOT NULL DEFAULT false,         -- model call failed and the offline fallback ran
  ADD COLUMN waited_ms int NOT NULL DEFAULT 0,              -- total backoff sleep
  ADD COLUMN tool_calls int;
