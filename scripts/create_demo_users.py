"""Give the demo accounts a password, and create a support-team account.

WHY: sign-in needs passwords. This sets the SAME demo password for the three fake customers and creates
one staff account, so you (or a recruiter trying the demo) can sign in. The password is stored only as a
hash. Real users would choose their own passwords through a sign-up page.

Run:  python scripts/create_demo_users.py                 (uses the demo password below)
      python scripts/create_demo_users.py my-own-password  (choose another one)
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import auth  # noqa: E402
from app.db import get_connection  # noqa: E402

DEMO_PASSWORD = "shopease-demo"
STAFF = ("agent@shopease.example", "Sam Support")


def main() -> None:
    password = sys.argv[1] if len(sys.argv) > 1 else DEMO_PASSWORD
    with get_connection() as conn:
        auth.ensure_schema(conn)
        customers = conn.execute("SELECT email FROM customers ORDER BY id").fetchall()
        for c in customers:
            conn.execute("UPDATE customers SET password_hash = %s WHERE email = %s", (auth.hash_password(password), c["email"]))
        conn.execute(
            """INSERT INTO staff_users (email, full_name, password_hash) VALUES (%s, %s, %s)
               ON CONFLICT (email) DO UPDATE SET password_hash = EXCLUDED.password_hash""",
            (STAFF[0], STAFF[1], auth.hash_password(password)),
        )
    print("Demo accounts ready:")
    for c in customers:
        print(f"  customer  {c['email']}")
    print(f"  staff     {STAFF[0]}")
    print(f"Password for all of them: {password}")


if __name__ == "__main__":
    main()
