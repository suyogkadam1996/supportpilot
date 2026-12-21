-- WHY THIS FILE EXISTS
-- This creates the ShopEase database the agent will use: customers, their orders, and support tickets.
-- It runs automatically the first time the database container starts.
-- All data here is FAKE (see docs/customer-brief.md).

-- pgvector: lets Postgres store embeddings and search them by meaning. We only switch it on now;
-- step 2 (RAG) uses it.
CREATE EXTENSION IF NOT EXISTS vector;

-- Customers. In a real system this would come from the shop's user accounts.
CREATE TABLE customers (
    id          SERIAL PRIMARY KEY,
    email       TEXT UNIQUE NOT NULL,
    full_name   TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Orders. The agent can READ these, never change them (see "scope limits" in the customer brief).
CREATE TABLE orders (
    id              TEXT PRIMARY KEY,               -- e.g. 'SE-1001': what customers see on their receipt
    customer_id     INTEGER NOT NULL REFERENCES customers(id),
    status          TEXT NOT NULL CHECK (status IN ('processing', 'shipped', 'delivered', 'cancelled', 'returned')),
    items           JSONB NOT NULL,                 -- list of {name, qty, price}
    total_eur       NUMERIC(10, 2) NOT NULL,
    carrier         TEXT,
    tracking_number TEXT,
    ordered_at      TIMESTAMPTZ NOT NULL,
    delivered_at    TIMESTAMPTZ
);

-- Tickets. The agent creates one when it cannot solve a problem, so a human takes over.
CREATE TABLE tickets (
    id              SERIAL PRIMARY KEY,
    customer_id     INTEGER NOT NULL REFERENCES customers(id),
    order_id        TEXT REFERENCES orders(id),
    subject         TEXT NOT NULL,
    description     TEXT NOT NULL,
    priority        TEXT NOT NULL CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
    status          TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_progress', 'closed')),
    created_by      TEXT NOT NULL DEFAULT 'supportpilot',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------- Fake data ----------
INSERT INTO customers (email, full_name) VALUES
    ('anna@example.com',  'Anna Schmidt'),
    ('ravi@example.com',  'Ravi Patel'),
    ('lucia@example.com', 'Lucia Romero');

INSERT INTO orders (id, customer_id, status, items, total_eur, carrier, tracking_number, ordered_at, delivered_at) VALUES
    ('SE-1001', 1, 'delivered',  '[{"name": "Cast iron pan 28cm", "qty": 1, "price": 49.90}]', 49.90, 'DHL', 'DHL123456', now() - interval '20 days', now() - interval '16 days'),
    ('SE-1002', 1, 'shipped',    '[{"name": "Knife set", "qty": 1, "price": 89.00}, {"name": "Cutting board", "qty": 2, "price": 15.50}]', 120.00, 'DPD', 'DPD987654', now() - interval '3 days', NULL),
    ('SE-1003', 2, 'processing', '[{"name": "Espresso machine", "qty": 1, "price": 249.00}]', 249.00, NULL, NULL, now() - interval '1 day', NULL),
    ('SE-1004', 2, 'returned',   '[{"name": "Blender", "qty": 1, "price": 79.00}]', 79.00, 'UPS', 'UPS555111', now() - interval '35 days', now() - interval '30 days'),
    ('SE-1005', 3, 'cancelled',  '[{"name": "Table lamp", "qty": 2, "price": 34.00}]', 68.00, NULL, NULL, now() - interval '10 days', NULL),
    ('SE-1006', 3, 'delivered',  '[{"name": "Bath towels set", "qty": 1, "price": 39.90}]', 39.90, 'DHL', 'DHL777888', now() - interval '6 days', now() - interval '2 days');
