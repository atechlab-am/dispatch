FROM python:3.13-slim AS base

WORKDIR /app

# ── Test target ────────────────────────────────────────────────────────────────
FROM base AS test

COPY backend/requirements-dev.txt backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt

COPY backend/ .
COPY VERSION /app/VERSION
COPY docs/ /app/docs

ENV DATABASE_URL=sqlite:///./test.db
ENV SECRET_KEY=test-secret-key-at-least-32-chars-long
CMD ["python3", "-m", "pytest", "tests/", "-v"]

# ── Production target ──────────────────────────────────────────────────────────
FROM base AS production

# postgresql-client provides pg_dump/pg_restore, used by the backup feature.
# gosu lets the entrypoint drop from root to the app user after fixing volume ownership.
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client gosu \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ .
COPY VERSION /app/VERSION
COPY docs/ /app/docs

RUN addgroup --system app && adduser --system --ingroup app app
RUN mkdir -p /app/uploads/documents && chown -R app:app /app && chmod +x entrypoint.sh

# No `USER app` here on purpose: the container starts as root only long enough for entrypoint.sh to
# hand /app/uploads (a named volume, root-owned on older installs) to the app user, then it
# re-executes itself as `app` via gosu. gunicorn and everything it spawns never run as root.

CMD ["./entrypoint.sh"]
