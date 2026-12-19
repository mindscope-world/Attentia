#!/bin/sh
set -e
alembic upgrade head
python -m app.seed
celery -A app.core.celery_app worker -B -s /tmp/celerybeat-schedule -Q default,media -l info --concurrency 1 &
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-10000}" --proxy-headers
