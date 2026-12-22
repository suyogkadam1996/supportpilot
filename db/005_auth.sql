-- WHY THIS FILE EXISTS
-- Real sign-in. Until now a customer was identified by the email typed into each request, so anyone
-- could claim to be anyone. Now each account has a password, stored only as a HASH (see app/auth.py),
-- and support staff get their own accounts with a different role.
-- Safe to run many times. Run automatically by the app.

ALTER TABLE customers ADD COLUMN IF NOT EXISTS password_hash TEXT;

CREATE TABLE IF NOT EXISTS staff_users (
    id            SERIAL PRIMARY KEY,
    email         TEXT UNIQUE NOT NULL,
    full_name     TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
