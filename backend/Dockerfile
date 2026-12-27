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
# pg_dump refuses a server newer than itself. PG_CLIENT_MAJOR (set by upgrade-postgres.sh) installs that
# version from postgresql.org; empty means Debian's own, which covers PostgreSQL 17 and older.
# gosu lets the entrypoint drop from root to the app user after fixing volume ownership.
ARG PG_CLIENT_MAJOR=""
RUN apt-get update \
    && if [ -n "$PG_CLIENT_MAJOR" ]; then \
         apt-get install -y --no-install-recommends ca-certificates postgresql-common \
         && /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y; \
       fi \
    && apt-get install -y --no-install-recommends "postgresql-client${PG_CLIENT_MAJOR:+-$PG_CLIENT_MAJOR}" gosu \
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
