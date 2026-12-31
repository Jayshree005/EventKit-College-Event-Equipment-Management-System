#!/usr/bin/env bash
set -o errexit

python -m pip install -r requirements.txt
python manage.py collectstatic --no-input

if [[ -n "${DATABASE_URL:-}" ]]; then
    python manage.py migrate --noinput
else
    printf '%s\n' 'DATABASE_URL is unset; skipping database migrations (local build).'
fi
