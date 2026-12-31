# Operations guide

Day-2 operations reference: health checks, logs, and common failure modes. For install/update/
backup/restore/Postgres-upgrade procedures, see the [README](../README.md) — this doc doesn't
repeat those.

## Services

`docker compose ps` shows four services:

| Service          | Purpose                                  | Port (host)         |
|-------------------|-------------------------------------------|----------------------|
| `postgres`         | Database                                   | not exposed by default |
| `backend`           | FastAPI app, serves `/api/*`               | not exposed directly (proxied) |
| `frontend`          | Staff app (nginx, serves built SPA + proxies `/api`) | 80 |
| `frontend-portal`   | Client Portal (nginx, separate build target) | `PORTAL_PORT` (default 8080) |

`frontend` and `frontend-portal` both `depends_on: backend` with `condition: service_healthy` —
they won't start until the backend's own healthcheck passes.

**Container hardening:** the backend starts as root only to hand the `uploads_data` volume to its
`app` user, then drops privileges (gunicorn never runs as root). All app containers drop every Linux
capability except the few they need and set `no-new-privileges`. Upgrading from an older version
needs no manual step — existing uploads are re-owned on first start. The portal's nginx also rate
limits `/api/portal/*` per client IP (30 req/s, burst 60, then HTTP 429); if the portal sits behind
another reverse proxy, all users share that proxy's IP, so keep the limit generous.

**Rate limiting and your proxy chain:** the backend rate-limits logins, 2FA, refresh, restore and a few
public routes per *client IP*. It finds that IP from `X-Forwarded-For`, trusting only the entries added
by the proxies you declare in `TRUSTED_PROXY_COUNT` (default `1` in `docker-compose.yml` = the bundled
nginx). If you put another reverse proxy, CDN or tunnel in front of that nginx (e.g. Cloudflare), set it
to `2`, and so on; if it's too low every user looks like the proxy and shares one limit, if it's too high
a client could pick its own IP. Outside compose the default is `0` (ignore `X-Forwarded-For`).

## Health checks

- Backend: `GET /health` (unauthenticated) — checks it can run `SELECT 1` against Postgres.
  Returns `{"ok": true}` (200) or `{"ok": false, "error": "db_unavailable"}` (503).
  ```bash
  curl http://localhost/api/health   # via frontend's proxy
  ```
- Postgres: compose healthcheck runs `pg_isready` every 5s.
- Backend: compose healthcheck curls `/health` every 10s.
- `frontend` / `frontend-portal`: compose healthcheck requests `/` every 15s.

`docker compose ps` shows `healthy`/`unhealthy`/`starting` per service — check this first when
something won't come up.

## Background jobs

The backend runs recurring tickets, recurring invoices, SLA-breach notifications and scheduled backups
in the background. With more than one worker (`WEB_CONCURRENCY`, default 2) only one worker runs a given
job at a time (a PostgreSQL advisory lock), so nothing is created or sent twice. Scheduled backups
run when there's been no successful backup in the last `BACKUP_INTERVAL_HOURS` (checked every 15
minutes, so a restart doesn't delay them; a failure is retried after 30 minutes).

Recurring tickets and invoices keep the day of the month they were set up with: a schedule for the 31st runs on
the last day of shorter months and returns to the 31st after. Editing a schedule keeps its next date, unless the
interval changes. Invoices made by a schedule or from a quote are due after `INVOICE_DUE_DAYS` (default 30) days.

A backup is uploaded under a temporary name (`.partial`) and renamed when it is complete, so a file without
that ending is a whole one.

A backup that was interrupted (crash, restart) is marked failed at the next startup, and "Backup now"
while another backup is running is refused. After a restore the whole server restarts (all workers),
so expect a short outage and a fresh login. A backup from an older version is upgraded during that
restart. A restore needs free space on the uploads volume for a second copy of the uploads, plus the
database as plain SQL. If a restore fails, nothing is changed; the reason is shown and logged. If the
container is killed part-way, look in `/app/uploads/.restore-*/replaced` for the previous files before
removing that folder.

## Logs

```bash
docker compose logs -f backend           # most app errors surface here
docker compose logs -f postgres
docker compose logs -f frontend frontend-portal   # nginx access/error logs
docker compose logs -f --tail 200 backend         # last 200 lines, no follow
```

No external log aggregation by default — logs live in each container's stdout/stderr, subject
to Docker's own log rotation settings.

## Replacing SECRET_KEY

`SECRET_KEY` in `.env` signs every sign-in token: whoever knows it can sign in as any user. Until 1.77.1,
`.env.example` and `.env.demo` contained a ready-to-use value. Those values are public, and since 1.77.2 Dispatch
refuses to start with one of them. The steps are the same for any other key you want to replace.

1. Copy `.env` to a safe place.
2. Make a new key: `openssl rand -hex 32`.
3. In `.env`, set `SECRET_KEY` to the new key.
4. Only if anyone uses two-factor sign-in (2FA): add the **old** `SECRET_KEY` value to `TOTP_ENCRYPTION_KEY_OLD`
   (comma-separated if it already has a value). Do this even if `TOTP_ENCRYPTION_KEY` is set, because an account
   that has not signed in with 2FA since then may still depend on the old key.
5. Load the new settings: `docker compose up -d` (bare metal: restart the backend service).

The old value in step 4 is only used to read stored 2FA secrets, never to accept a sign-in, so a public example value
is allowed there. Each secret is encrypted again, with the current key, the next time that user signs in with 2FA.
Once all of them have, remove the old value from `TOTP_ENCRYPTION_KEY_OLD`. Without step 4 those users have to set up 2FA
again; if that already happened, adding the old value repairs it.

Tokens signed with the old key stop working at once. API keys, passwords, the database and uploads don't depend on
`SECRET_KEY`. If the old key was a public example value and other people could reach the app, also check Settings for
users and API keys you don't know.

## Common failure modes

**Backend stuck `unhealthy` / restarting**
- `docker compose logs backend` — almost always a startup-time error: bad `DATABASE_URL`,
  missing `SECRET_KEY`, a `SECRET_KEY` that is a public example value (see
  [Replacing SECRET_KEY](#replacing-secret_key)), or a failed migration.
- Confirm `postgres` is `healthy` first (`docker compose ps`) — the backend won't even start
  its own healthcheck loop meaningfully if Postgres isn't reachable.

**Frontend/portal won't start**
- Check `backend` is `healthy` — both depend on it via `condition: service_healthy` and will
  sit in `Created`/`Waiting` until it is.

**502/504 from nginx**
- Backend container is down or still starting — `docker compose ps`, then `docker compose logs
  backend`.

**Migrations didn't apply after an update**
- `upgrade.sh`/`scripts/*/update.*` run migrations automatically on backend startup — check
  `docker compose logs backend` for Alembic output near the top of the log (that's where startup
  logs land, before request logs start interleaving).
- To check current migration state manually:
  ```bash
  docker compose exec backend alembic current
  docker compose exec backend alembic history
  ```

**Need a one-off shell into a container**
```bash
docker compose exec backend bash
docker compose exec postgres psql -U ${POSTGRES_USER:-dispatch} -d ${POSTGRES_DB:-dispatch}
```

**Stripe webhook not firing**
- The webhook endpoint (`/api/payments/webhook`) is proxied through `nginx.portal.conf` by
  default — no manual nginx config needed. If webhooks still aren't arriving: confirm the
  webhook URL configured in the Stripe dashboard points at the Client Portal's public URL
  (`PORTAL_URL`) + `/api/payments/webhook`, and that `STRIPE_WEBHOOK_SECRET` matches the
  signing secret Stripe shows for that endpoint.

## Where things live

- Uploaded files (ticket attachments, document library): Docker volume `uploads_data`, mounted
  at `/app/uploads` in the `backend` container.
- Database: Docker volume `postgres_data`.
- `.env`: repo root, next to `docker-compose.yml` — not itself in a volume, lives on the host.
