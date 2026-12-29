#!/bin/sh
# Starts the website. Without Redis, reminders run next to it in the same container.
set -e
python manage.py migrate --noinput
if [ -z "$REDIS_URL" ]; then python manage.py run_reminders --forever & fi
exec gunicorn config.wsgi --bind "0.0.0.0:${PORT:-8000}" --workers "${WEB_WORKERS:-2}" --threads 4
