-- WHY THIS FILE EXISTS
-- Adds the fields the AI fills in when it sorts a ticket (triage), and the fields a human fills in
-- when they review the AI's draft reply. "ADD COLUMN IF NOT EXISTS" makes it safe to run many times
-- and keeps all existing tickets. Run automatically by the app (app/triage.py, ensure_schema).

ALTER TABLE tickets ADD COLUMN IF NOT EXISTS category          TEXT;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS sentiment         TEXT;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS summary           TEXT;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS draft_reply       TEXT;      -- written by the AI, never sent automatically
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS draft_sources     JSONB;     -- the policy sections the draft is based on
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS triage_confidence REAL;      -- 0 to 1: how sure the AI is
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS triaged_at        TIMESTAMPTZ;

-- Human review ("human in the loop"): the draft only goes out after a person approves it.
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS review_status     TEXT NOT NULL DEFAULT 'pending';
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS final_reply       TEXT;      -- what was actually sent
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS reviewed_at       TIMESTAMPTZ;
