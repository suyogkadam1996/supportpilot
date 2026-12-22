"""Sign-in: check passwords safely and issue tokens.

WHY THIS FILE EXISTS
Until now, the API trusted whatever email arrived with each request, so anyone could pretend to be
Anna and read her orders. All the careful "only your own orders" rules depended on that one weak spot.
Now:
  1. A person signs in with email + password.
  2. We check the password against a stored HASH (never the password itself).
  3. We hand back a TOKEN: a signed note saying "this is anna@example.com, a customer, valid for
     8 hours". Every later request carries the token, and the server reads the identity from it.
     The client can no longer choose who it is.

PASSWORD HASHING, IN SIMPLE WORDS
A hash is a one-way scramble: easy to compute from the password, practically impossible to reverse.
We store only the scramble. At sign-in we scramble what was typed and compare.
  - "salt": a random value mixed in per user, so two people with the same password get different hashes.
  - scrypt: a deliberately SLOW hash, so an attacker who steals the table can't try billions of guesses.
It comes with Python, so no extra library is needed.

TOKENS (JWT)
A JWT (JSON Web Token) is readable data plus a signature made with a server secret (AUTH_SECRET).
Changing even one letter breaks the signature, so a customer can't edit "anna" into "ravi".
"""

import base64
import hashlib
import hmac
import os
import secrets
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import jwt
import psycopg

SCHEMA_FILE = Path(__file__).resolve().parent.parent / "db" / "005_auth.sql"
TOKEN_LIFETIME_SECONDS = 8 * 3600
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}  # standard cost settings: ~50 ms per check, ~16 MB memory
DEV_SECRET = "dev-only-insecure-secret-set-AUTH_SECRET-instead"  # used only if AUTH_SECRET is not set

Role = Literal["customer", "staff"]


@dataclass(frozen=True)
class User:
    email: str
    name: str
    role: Role


def ensure_schema(conn: psycopg.Connection) -> None:
    conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Passwords
# ---------------------------------------------------------------------------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    _, salt_b64, digest_b64 = stored.split("$")
    digest = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64), **_SCRYPT)
    # WHY compare_digest: a normal "==" can stop at the first different byte, and the time it takes
    # leaks information. compare_digest always takes the same time.
    return hmac.compare_digest(digest, base64.b64decode(digest_b64))


def authenticate(conn: psycopg.Connection, email: str, password: str) -> User | None:
    """Return the user if email and password match, otherwise None."""
    ensure_schema(conn)
    email = email.strip().lower()
    staff = conn.execute("SELECT email, full_name, password_hash FROM staff_users WHERE email = %s", (email,)).fetchone()
    if staff and verify_password(password, staff["password_hash"]):
        return User(staff["email"], staff["full_name"], "staff")
    customer = conn.execute("SELECT email, full_name, password_hash FROM customers WHERE email = %s", (email,)).fetchone()
    if customer and verify_password(password, customer["password_hash"]):
        return User(customer["email"], customer["full_name"], "customer")
    # WHY one answer for both "no such user" and "wrong password": telling them apart would let
    # anyone test which emails have an account.
    return None


# ---------------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------------
def _secret() -> str:
    secret = os.getenv("AUTH_SECRET")
    if not secret:
        print("WARNING: AUTH_SECRET is not set; using an insecure development secret.", file=sys.stderr)
        return DEV_SECRET
    if len(secret) < 32:
        # WHY: a short secret can be guessed by trying many values. Create a good one with:
        #   python -c "import secrets; print(secrets.token_urlsafe(32))"
        print("WARNING: AUTH_SECRET is shorter than 32 characters; tokens could be forged.", file=sys.stderr)
    return secret


def create_token(user: User, now: float | None = None) -> str:
    issued = int(now or time.time())
    payload = {"sub": user.email, "name": user.name, "role": user.role, "iat": issued, "exp": issued + TOKEN_LIFETIME_SECONDS}
    return jwt.encode(payload, _secret(), algorithm="HS256")


def read_token(token: str) -> User | None:
    """Return the user in a valid token, or None if it's expired, edited or signed with another secret."""
    try:
        # WHY list the algorithm: otherwise an attacker could send a token claiming "no signature needed".
        data = jwt.decode(token, _secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    if data.get("role") not in ("customer", "staff"):
        return None
    return User(data["sub"], data.get("name", ""), data["role"])
