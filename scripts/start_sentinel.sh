#!/usr/bin/env bash
# Start the Sentinel AI gateway next to SupportPilot, on this computer.
#
#     bash scripts/start_sentinel.sh
#
# The first time, it downloads Sentinel, gives it its own database and Python environment, creates an
# app key for SupportPilot, and saves the address and key in .env (never uploaded to GitHub).
# After that it only starts Sentinel. Stop it with Ctrl+C.
# To use SupportPilot without Sentinel again: delete the two SENTINEL_ lines from .env.
set -euo pipefail

here="$(cd "$(dirname "$0")/.." && pwd)"
sentinel="$(dirname "$here")/sentinel-llm-gateway"
main_db="${DATABASE_URL:?DATABASE_URL is not set}"
export DATABASE_URL="${main_db%/*}/sentinel"   # same server, separate database

if [ -d "$sentinel/.git" ]; then
    git -C "$sentinel" pull --quiet --ff-only || echo "Could not update Sentinel, using the copy you have."
else
    echo "Downloading Sentinel..."
    git clone --quiet "${SENTINEL_REPO:-https://github.com/suyogkadam1996/sentinel-llm-gateway}" "$sentinel"
fi

cd "$sentinel"
# Its own environment, so its library versions can't disturb SupportPilot's.
[ -x .venv/bin/python ] || python3 -m venv .venv
echo "Installing Sentinel's libraries..."
.venv/bin/pip install --quiet -r requirements.txt

.venv/bin/python - "$main_db" <<'PY'
import sys
import psycopg
with psycopg.connect(sys.argv[1], autocommit=True) as conn:
    if not conn.execute("SELECT 1 FROM pg_database WHERE datname = 'sentinel'").fetchone():
        conn.execute("CREATE DATABASE sentinel")
PY
.venv/bin/python scripts/setup_database.py

touch "$here/.env"
if ! grep -q "^SENTINEL_API_KEY=" "$here/.env"; then
    create_app() { .venv/bin/python scripts/apps.py create "$1" | sed -n 's/^export SENTINEL_API_KEY=//p'; }
    # If the name is taken (the old key was lost), add the date to make a new one.
    key="$(create_app supportpilot 2>/dev/null || create_app "supportpilot-$(date +%m%d-%H%M)")"
    [ -n "$key" ] || { echo "Could not create an app key."; exit 1; }
    # Start on a new line, also when .env doesn't end with one.
    printf '\nSENTINEL_URL=http://localhost:8000/v1\nSENTINEL_API_KEY=%s\n' "$key" >> "$here/.env"
    echo "SupportPilot now uses Sentinel (saved in .env)."
fi

echo "Starting Sentinel. Leave this terminal open."
exec .venv/bin/python -m uvicorn sentinel.main:create_app --factory --port 8000
