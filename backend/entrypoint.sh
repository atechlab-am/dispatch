#!/bin/sh
set -e

# Started as root: fix ownership of the uploads volume (named volumes mount root-owned, and installs
# created before 1.57.0 ran as root so their files are root-owned), then drop to the app user.
if [ "$(id -u)" = "0" ]; then
    mkdir -p /app/uploads/documents
    chown -R app:app /app/uploads
    exec gosu app "$0" "$@"
fi

mkdir -p /app/uploads/documents
# Before the migrations: a refused start must not have changed the database.
python3 -m app.secret_key_check
python3 -m alembic upgrade head
exec gunicorn app.main:app \
    -k uvicorn.workers.UvicornWorker \
    --workers ${WEB_CONCURRENCY:-2} \
    --bind 0.0.0.0:8000 \
    --access-logfile - \
    --error-logfile -
