#!/usr/bin/env bash
# End-to-end UI check: real Django server + jsdom driving login -> list -> detail -> action -> logout.
set -e
cd "$(dirname "$0")/.."
export E2E_PASS="$(python3 -c 'import secrets;print(secrets.token_hex(8))')"
export HRMS_DB_PATH="$(mktemp -d)/e2e.sqlite3"
(cd e2e && [ -d node_modules ] || npm install --silent)
python manage.py migrate -v0 && python manage.py shell < e2e/seed.py
python manage.py runserver 127.0.0.1:8765 --noreload >/dev/null 2>&1 &
SP=$!; trap 'kill $SP 2>/dev/null' EXIT; sleep 3
(cd e2e && node run.js)
