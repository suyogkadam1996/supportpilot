-- WHY THIS FILE EXISTS
-- Long-term memory: what SupportPilot remembers about each customer between conversations,
-- e.g. "prefers to be contacted by email" or "reported a cracked pan (SE-1001) on 22 Dec".
-- Every memory belongs to exactly one customer, so one customer's memories can never be shown to another.
-- Safe to run many times ("IF NOT EXISTS"). Run automatically by the app (app/memory.py).

CREATE TABLE IF NOT EXISTS customer_memories (
    id          SERIAL PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL CHECK (kind IN ('preference', 'fact', 'issue', 'conversation')),
    content     TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS customer_memories_customer_idx ON customer_memories (customer_id, created_at DESC);
