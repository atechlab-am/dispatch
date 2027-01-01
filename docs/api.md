# API & API Keys

Everything the Dispatch web app does goes through its REST API under `/api`. Scripts and AI agents can use
the same API with a **personal API key**.

## Turning it on

API keys are **off by default**. An administrator sets `FEATURE_API_KEYS=true` in `.env` and restarts the
app (`docker compose up -d`). The **Settings → API Keys** tab then appears for every user.

Related settings (all optional, see `.env.example`):

| Setting | Default | Meaning |
|---|---|---|
| `API_KEY_MAX_DAYS` | 365 | Longest lifetime a key can have |
| `API_KEY_MAX_PER_USER` | 10 | Active keys per user |
| `API_KEY_RATE_LIMIT` | 300/minute | Requests per key, counted per backend worker |

The per-key IP allow-list uses the same client address as rate limiting, so `TRUSTED_PROXY_COUNT` must match
the number of proxies in front of the backend (the bundled nginx counts as 1; add 1 for each reverse proxy in
front of it). Otherwise every request appears to come from your proxy.

## Creating a key

In **Settings → API Keys**, choose **+ New Key** and give it:

- a **name** saying what uses it ("nightly report", "Claude agent"),
- a **scope** (below),
- an **expiry** (30, 90, 180 or 365 days; every key expires),
- optionally, **allowed IP addresses** (single addresses or CIDR ranges such as `192.0.2.0/24`).

The key (`dsp_...`) is shown **once**. Dispatch keeps only a hash of it, so a lost key can't be recovered:
revoke it and make a new one.

## Scopes

A key acts as **you**: it has your role (admin or technician) and sees what you see. The scope narrows that:

| Scope | Allows | Use for |
|---|---|---|
| `read` | GET requests only | AI agents, reports, dashboards, anything that only looks |
| `write` | Create and update; **no deletes** (DELETE requests and bulk-delete routes are refused) | Scripts and agents that open tickets, add comments, log time |
| `full` | Everything your account can do | Only when a script genuinely needs to delete |

Give each script or agent its own key with the smallest scope that works, so you can revoke one without
breaking the others.

### What a key can never do

Whatever its scope, a key is refused (HTTP 403) on:

- sign-in, refresh, sign-out and 2FA (`/api/auth/*`, except `GET /api/auth/me`),
- creating, listing or revoking API keys,
- changing passwords and managing staff accounts (`/api/users` writes) or client portal accounts,
- backups and restore.

Those stay in the web app, behind a real sign-in.

## Using a key

Send it as a bearer token:

```bash
KEY=$(cat ~/.config/dispatch/api.key)      # keep the key in a file only you can read (chmod 600)
BASE=https://dispatch.example.com/api

# Who am I? (a quick way to test a key)
curl -s -H "Authorization: Bearer $KEY" $BASE/auth/me

# Open tickets, newest first
curl -s -H "Authorization: Bearer $KEY" "$BASE/tickets?status=Active&page_size=50"

# One ticket
curl -s -H "Authorization: Bearer $KEY" $BASE/tickets/TKT-2026-00042

# Search tickets, clients, invoices and quotes
curl -s -H "Authorization: Bearer $KEY" "$BASE/search?q=printer"

# Add an internal comment (write or full scope)
curl -s -X POST -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
     -d '{"body": "Checked remotely: disk at 92%.", "is_internal": true}' \
     $BASE/tickets/TKT-2026-00042/comments
```

`PUT /tickets/{id}` replaces the whole ticket. To avoid undoing a change someone made since you read it, send the
ticket's `revision` back as `expected_revision`: you get a 409 if it changed in between. Without it, your version wins.

Python:

```python
import requests
s = requests.Session()
s.headers["Authorization"] = "Bearer " + open("/home/me/.config/dispatch/api.key").read().strip()
tickets = s.get("https://dispatch.example.com/api/tickets", params={"status": "Active"}).json()
```

### Every endpoint

`GET /api/openapi.json` returns the OpenAPI description of the whole API (any key scope, or a signed-in
user). Most HTTP clients, code generators and AI tools can read it directly.

### Good to know

- `GET /api/users/names` gives the id, name and active state of all staff to every role. `GET /api/users` (with
  email addresses and roles) is for admins.
- `PUT /api/clients/{id}` with a different `company` moves only that person. Add `"rename_company": true` to rename
  the company for all its contacts. A new company, a rename or a converted lead whose name another company already
  has is refused with `409`.
- Deleting a client and setting an invoice to `Void` are for admins.
- Amounts are rounded to 2 decimals on the way in; `NaN` and infinity are refused.

### Errors

| Status | Meaning |
|---|---|
| 401 | Key unknown, revoked, expired, owner deactivated, or API keys are turned off |
| 403 | Key valid but not allowed here: scope too small, blocked route, address not in its allow-list, or your role doesn't allow it |
| 429 | The key's rate limit was hit; wait and retry |

## AI agents

- Start with a **read** key. Move to **write** only for an agent that should change things, and avoid **full**.
- Point the agent at `/api/openapi.json` so it knows what exists, or give it a short list of the endpoints it
  needs.
- Changes made with a key show in a ticket's **Activity** as "Your Name (API key: key name)", so you can tell
  what the agent did.
- Use the IP allow-list for agents that run from a fixed machine, and a short expiry while trying things out.

## Managing keys

- **Settings → API Keys** shows each key's prefix, scope, expiry, last use (time and address) and status.
- **Revoke** stops a key immediately. Revoked and expired keys stay listed for the record.
- Administrators can tick **All users** to see and revoke anyone's keys.
- Deactivating a user stops all of their keys. Changing your password does **not** revoke your keys; revoke
  them yourself if you think a key leaked.
- **Restoring a backup restores its keys too**: a key revoked after that backup was made works again until you
  revoke it again. Check the list after a restore.
- A key is as good as a password. Over plain `http://` anyone who can watch the network can read it, so put
  Dispatch behind HTTPS before using keys beyond a network you trust.
- Every request made with a key is written to the backend log with the key's prefix (`docker compose logs backend`).
