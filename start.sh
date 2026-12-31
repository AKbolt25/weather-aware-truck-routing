#!/bin/sh
# Starts the whole app at http://localhost:8000. Use "./start.sh demo" for demo mode.
set -e
cd "$(dirname "$0")/backend"
[ "$1" = "demo" ] && export DEMO_DATA=1
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
.venv/bin/python manage.py migrate -v 0
echo "Open http://localhost:8000 in your browser. Press Ctrl+C to stop."
exec .venv/bin/python manage.py runserver --noreload 8000
