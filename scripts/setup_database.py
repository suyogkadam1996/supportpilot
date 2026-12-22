"""Set up a database from scratch: tables, sample data, policy search and demo accounts.

WHY THIS SCRIPT EXISTS
In Codespaces, the database container sets itself up. A cloud database (for the public demo) starts
completely empty, so this script does every setup step in the right order, in one go:

  1. tables and sample data       db/init.sql (only if the database is empty)
  2. later changes ("migrations") db/002 ... db/005, in number order; each is safe to run again
  3. policy documents             cut into sections, embedded, stored (like scripts/ingest_docs.py)
  4. demo accounts                password shopease-demo (like scripts/create_demo_users.py)

Running it twice is safe: nothing is duplicated.

Run against the cloud database (it asks for the connection string, and doesn't show or save it):
    python scripts/setup_database.py --cloud

Run against the codespace database:
    python scripts/setup_database.py
"""

import getpass
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main() -> None:
    if "--cloud" in sys.argv:
        # WHY getpass: the connection string contains the database password. getpass doesn't show it
        # on screen or keep it in the terminal history.
        url = getpass.getpass("Paste the cloud database connection string (it won't be shown), then press Enter: ").strip()
        if not url.startswith(("postgres://", "postgresql://")):
            sys.exit("That doesn't look like a Postgres connection string. It should start with postgresql://")
        os.environ["DATABASE_URL"] = url

    # Import after DATABASE_URL is set, so every module connects to the right database.
    from app import auth, memory, rag, triage
    from app.db import get_connection

    with get_connection() as conn:
        host = conn.info.host
        print(f"Connected to {host}")

        exists = conn.execute("SELECT to_regclass('public.customers') IS NOT NULL AS e").fetchone()["e"]
        if exists:
            print("1. Tables and sample data: already there, skipped")
        else:
            conn.execute((ROOT / "db" / "init.sql").read_text(encoding="utf-8"))
            print("1. Tables and sample data: created")

        rag.ensure_schema(conn)        # 002 documents
        triage.ensure_schema(conn)     # 003 ticket triage
        memory.ensure_schema(conn)     # 004 customer memory
        auth.ensure_schema(conn)       # 005 sign-in
        print("2. Migrations 002-005: applied")

        print("3. Policy documents: loading the embedding model (first time: ~70 MB download)...")
        chunks = rag.load_policy_chunks(ROOT / "data" / "policies")
        stored = rag.store_chunks(conn, chunks, rag.FastEmbedEmbedder())
        print(f"   stored {stored} sections")

        password = "shopease-demo"
        for c in conn.execute("SELECT email FROM customers").fetchall():
            conn.execute("UPDATE customers SET password_hash = %s WHERE email = %s", (auth.hash_password(password), c["email"]))
        conn.execute(
            """INSERT INTO staff_users (email, full_name, password_hash) VALUES ('agent@shopease.example', 'Sam Support', %s)
               ON CONFLICT (email) DO UPDATE SET password_hash = EXCLUDED.password_hash""",
            (auth.hash_password(password),),
        )
        print(f"4. Demo accounts: ready (password: {password})")

    print("\nDone. The database is ready for the web app.")


if __name__ == "__main__":
    main()
