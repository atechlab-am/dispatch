# Changelog

## [1.79.0] — 2027-01-01

Migration 0059 adds the table `hidden_duplicates`. Existing data is not changed.

### Added

- **"Not a duplicate" button** on the dashboard's duplicate warnings, for admins. It hides that warning for everyone.
  The warning comes back by itself when another record or another match joins it, and an admin can bring it back under
  "Hidden duplicate warnings".

## [1.78.0] — 2027-01-01

No database changes.

### Added

- **The dashboard warns about possible duplicates**: clients, leads and materials that look like they were entered more
  than once, with links to open them. It compares names, emails, phone numbers and lead websites, ignoring capitals,
  spaces, "Inc"/"Ltd" and how a phone number is written. Contacts of one company are not duplicates, and two people may
  share a name. The warning only shows when there is something to check, and nothing is changed by itself.

### Changed

- **A company name can only be used once.** Adding or renaming a company, or converting a lead, with a name that is
  already taken now gives an error, and you choose a different name. Companies that already share a name keep it.
- **Only admins can delete clients and void invoices.** Technicians no longer see those choices.

## [1.77.3] — 2026-12-31

Fixes only, no database changes.

### Security — please update if you use API keys

- **An API key with "write" access could change user accounts**, including making its owner an admin, by adding a coded
  line break to the web address. Such addresses are now refused. If you have used API keys, search your web server logs
  for `%0A` in addresses under `/api/`.
- Guessing client portal addresses had no limit: each new guess started a fresh count.
- Installs without Docker did not send the browser protection headers that Docker installs send. New installs do now.
  For an existing one, copy the `add_header` lines from `scripts/linux/install-bare-metal.sh` (or the Windows script)
  into its nginx settings.
- Some custom print templates were opened without the protection against scripts.

### Fixed — wrong or lost data

- Times were saved wrong when the database ran in a local time zone instead of UTC. Docker installs use UTC and are not
  affected. Times that were already saved wrong are not corrected.
- Converting a lead twice at the same moment created duplicate clients.
- A payment, cancellation, approval or rejection recorded while the invoice or quote was being emailed was overwritten.
- Hours on emailed tickets without a technician were missing from the technician report.
- Moving an appointment set its length back to one hour.
- Converting a lead threw away unsaved edits. It now asks you to save first.
- Saving a draft quote could remove its link to a ticket.

### Fixed — other

- Ticket templates did not fill in the description, internal notes and travel fee.
- The ticket list could be out of date when opened, or keep an old technician filter after a click on the dashboard.
- "Stop Timer" seemed to do nothing when someone else had already stopped the timer.
- Repeating tickets did not notify their technician.
- Emails between 1 and 2 MB never became tickets, because the portal's web server refused them. An existing install without Docker
  needs the `client_max_body_size` line from the install script.
- A recurring invoice could not be saved for a client without an email address. One is now needed only for automatic sending.
- Prices like "inf" in a materials import could crash it. That row is now reported as an error.
- Backups failed when `DATABASE_URL` contained a password with coded special characters.
- `upgrade-postgres.sh` could stop without a message, or start restoring before the new database was ready.
- A refused quote status change showed an internal code name.

## [1.77.2] — 2026-12-30

No database changes.

### Security — please read before you update

- **Dispatch no longer starts with a `SECRET_KEY` copied from `.env.example` or `.env.demo`.** Those values are public,
  and whoever knows the key can sign in as any user. Installs made with the install scripts have their own random key
  and are not affected. Compare yours before you update:

  ```bash
  grep '^SECRET_KEY=' .env | cut -d= -f2- | tr -d '\r\n' | sha256sum
  ```

  If the result starts with `09d9e3ac116e`, `b7560d2c677f` or `e3a585830240`, replace the key **first**:
  1. Make a new one with `openssl rand -hex 32` and set it as `SECRET_KEY` in `.env`.
  2. If anyone uses two-factor sign-in (2FA), add the **old** value to `TOTP_ENCRYPTION_KEY_OLD` in `.env`. Without this
     they have to set up 2FA again.
  3. Run `docker compose up -d`.

  Details: `docs/operations.md`, "Replacing SECRET_KEY". No data is lost if Dispatch refuses to start: the check runs before
  anything in the database changes, and it starts again once the key is replaced.

### Changed

- `.env.example` and `.env.demo` no longer contain a key or a database password. The install scripts fill in random values
  when either is empty in an existing `.env`; values that are set are never changed
- An existing install that still has the old example database password keeps working. The database is not reachable from
  outside the containers
- The update scripts check the key with the new version before they stop the running one
- Examples in the documentation and on the API Keys page use neutral addresses

## [1.77.1] — 2026-12-30

No database changes.

### Changed

- New Dispatch logo: the default browser tab icon, the first-time setup screen and the footer. Logos and icons you set in Settings are not affected
- The project moved on GitHub to `atechsolutionsqc/dispatch`: the install commands, install scripts and footer link use the new address. GitHub redirects the old one for now; to update an existing install, run `git remote set-url origin https://github.com/atechsolutionsqc/dispatch.git` (or the SSH address if you use SSH) and change `GITHUB_REPO` in `.env` if it is set
- The setup screen shows a made-up name as its example

## [1.77.0] — 2026-12-27

Second round of fixes from the code review. Migration `0058` runs at the first start.

### Changed — please read
- **Invoices from a schedule or a quote now get a due date**: 30 days, new setting `INVOICE_DUE_DAYS`.
- **Draft invoices no longer count** as billed or owed in statements, client totals, the revenue report and the
  aging report, unless a payment was recorded on them.
- **SLA**: the clock also stops while a ticket is Resolved or Closed. The response counts as given at the first
  public staff comment or when the ticket leaves Open. Late answers and late solutions are reported separately.
- Signing out ends only that session. Other devices stay signed in.

### Fixed — tickets
- "Export CSV" did nothing.
- Technicians saw no names: they couldn't assign tickets and their Schedule had no columns.
- The board had no "On Hold" column, and columns outside the chosen filter looked empty. They now say so, and the
  status filter can be changed on the board too. "Export" is only shown to admins, who are the only ones allowed to use it.
- An hour rate of 0 was replaced by the standard rate. A material quantity like 1.5, or an empty one, blocked saving.
- A service that is not in the price list was dropped on save without a word. The line now says so.
- Weekends in the SLA were counted in UTC, not in the office time zone. A changed priority or client forgot earlier pauses.
- Stopping a timer added a line without a date until the page was reloaded.
- Clients added on the Clients or Leads page were missing from "New Ticket" until a reload.

### Fixed — invoices and quotes
- Sending an invoice and then saving it put it back to Draft; recording a payment made Save fail.
- Adding or removing a ticket replaced unsaved line edits. PDF, Send and ticket actions now ask you to save first.
- Tickets ticked for one client stayed ticked after changing to another client.
- If tickets could not be added to a new invoice, only "Invoice created" was shown.
- Recurring lines with an amount but no description were dropped.
- Two people converting the same quote, or recording a payment, at the same moment could create it twice.
- The preview of the tax could be 1 cent lower than the saved amount.
- Removing a ticket from the invoice that was made from it is refused while its lines are still there.
- Monthly schedules for the 29th-31st drifted to the 28th for good. Editing a schedule moved its next date.
- New invoices and quotes got the date the page was loaded on, not today's.

### Fixed — clients and portal
- Editing a business could replace the name of the person on its first record with the company name.
- Renaming a company left its other contacts, and their portal users, behind under the old name.
- Changing a portal address removed the client's SLA tier. Errors while creating a client were not shown.
- Residential clients could not get a portal user.

### Fixed — other
- A deactivated staff account can be activated again in Settings.
- The app signed people out when the server was briefly unreachable. Signing out right after typing lost the last edit.
- Technicians are told when an appointment is moved, cancelled or given to somebody else.
- Incoming email: a database outage no longer loses the message, a message delivered twice makes one ticket, and the
  ticket is linked to the client with that address.
- Backups are uploaded under a temporary name first, so an interrupted one can't be mistaken for a good one, and no
  longer need room in `/tmp`.
- `upgrade-postgres.sh` stops the backend before copying the data and installs the matching client tools, without
  which backups failed after the upgrade. The update scripts build before they stop the app.
- Reports say so when they can't be loaded. After a restore the page reloads by itself.
- A click next to the lead window closed it and lost the edits.

### Security
- The client portal enforces the first password change on the server, and locks an account for 15 minutes after 10
  wrong passwords.
- The bare-metal installer binds the backend to this machine only.

## [1.76.2] — 2026-12-27

### Fixed — tickets
- Internal notes were printed on the client PDF. They no longer are.
- The business/residential button removed all services and labour hours, even when the type didn't change. It now
  asks before removing services (the price lists differ) and keeps the labour hours.
- Choosing another client kept the previous client's email, phone and address when the new one had none, so mail
  could go to the wrong customer.
- The ticket list stopped at the newest 25 without saying so. Active tickets are now all loaded; other filters
  show 100 at a time with "Load more".

### Fixed — times
- Times were 4-5 hours off in Quebec: appointments, SLA countdowns, comments, history and notifications. The API now
  marks every timestamp as UTC (ends in `Z`). Scripts that read times from the API should check that they handle it.
- Appointment notifications give the office time. New setting `APP_TIMEZONE` (default `America/Toronto`).
- The SLA and technician reports took the last change as the moment a ticket was resolved, so invoicing or payment
  made work late and moved it to another month. Tickets now keep `resolved_at`; migration `0057` fills it for existing
  tickets from their history.
- Those reports now count days in the office time zone, and read only the period asked for instead of all records.
- After 7 or 8 pm, new invoices, quotes, payments and labour lines got tomorrow's date.

### Fixed — other
- Importing leads with an `id` column emptied every field whose column was not in the file. Those are now left alone.
- Stripe webhooks failed on every real event, so a card payment would not have been recorded.
- A rejected form (for example a password that is too short) could turn the whole app white. The reason is now shown,
  and an error on one page no longer takes down the others.

### Security
- Inbound-email replies from an address other than the ticket's client email are now stored as internal (staff-only) comments instead of client-visible ones, and replies per ticket are capped at 20 per hour regardless of sender. The URL-path secret is unchanged.
- Portal login now runs a dummy bcrypt check for unknown emails (no timing-based account enumeration) and matches the email case-insensitively. Per-account lockout is still open.

## [1.76.1] — 2026-12-27

### Fixed — Quebec tax rate
- The 14.975% rate was stored as 14.98%, printed that way on quotes and invoices, and used when totals were computed
  again (adding a ticket to an invoice, recurring invoices): 5 cents too much per $1,000. Tax rates now keep 5
  decimals. Migration `0056` corrects stored rates; amounts on existing documents are not changed.
- The tax dropdown shows a saved rate that is not one of the presets instead of "No tax".

### Fixed — ticket autosave
- A failed autosave was invisible. The editor now says that changes are not saved, tries again every 15 seconds when
  the server can't be reached, and has a "Try again" button. The same goes for a ticket without a title.
- An edit made less than 3 seconds before leaving the ticket was lost. It is now saved on the way out.
- Two people editing one ticket silently undid each other's changes. The second save is now refused, and the editor
  offers to load the latest version or replace it. API: tickets have a `revision`; send it back as
  `expected_revision` in `PUT /api/tickets/{id}` to get a 409 instead of overwriting. It is optional.

## [1.76.0] — 2026-12-22

### Added — API keys for scripts and AI agents
- Personal API keys (Settings → API Keys), sent as `Authorization: Bearer dsp_...`. Any route that accepts a
  staff login accepts a key. A key acts as its owner, with the owner's role, limited by its scope:
  **read** (GET/HEAD only), **write** (everything except deletes: DELETE requests and bulk-delete routes) or
  **full**. New keys default to read.
- Every key expires (1–`API_KEY_MAX_DAYS` days, default 90 in the UI), can be limited to IP addresses / CIDR
  ranges, is rate-limited per key (`API_KEY_RATE_LIMIT`, default 300/minute), and is capped at
  `API_KEY_MAX_PER_USER` active keys (default 10). Only the SHA-256 is stored; the key is shown once.
- Keys are refused, whatever the scope, on login/refresh/logout/2FA, password change, user and portal account
  management, backups/restore, and key management itself. `GET /api/auth/me` works (handy to check a key).
- Revoking a key, its expiry, or deactivating its owner stops it immediately. Admins can list and revoke
  every user's keys. Last use (time and IP) is shown; each key request is logged with the key's prefix.
- Audit-trail entries made with a key read "Name (API key: key name)".
- `GET /api/openapi.json` serves the OpenAPI description of every endpoint to a signed-in user or any key.
- New in-app doc page **API & API Keys** (`docs/api.md`) with curl examples and guidance for AI agents.
- Off by default: set `FEATURE_API_KEYS=true` (also passed through `docker-compose.yml`). Migration `0055`
  adds the `api_keys` table; it runs automatically on container start.

## [1.75.2] — 2026-12-22

### Security
- Removed the Pillow image library, which has a published vulnerability with no fix yet (CVE-2026-137940). Dispatch
  only used it to draw the 2FA setup QR code, and never the affected part. The code is now an SVG.

## [1.75.1] — 2026-12-22

### Fixed — restoring a backup
- **Restore never worked against PostgreSQL 16.** The request kept its own lock on the users table, so the restore
  waited for it forever and every other request queued up behind it. Past that, the image's PostgreSQL 17 tools send
  a setting older servers reject, and the uploads step deleted every file before failing on the volume's mount point.
- A restore now replaces the database in one transaction and swaps the files in with renames. If anything fails, both
  are left as they were and the reason is shown. If a table stays busy for 30 seconds it gives up instead of hanging.
- Backups made by an older version can be restored: tables added since are dropped, and the restart upgrades the data.
- A restore can't start while a backup is running, and it unpacks on the uploads volume instead of in memory.

### Fixed — billing
- Attaching a ticket to an invoice bills what the ticket shows. Hourly services were billed on top of their hour logs,
  and the travel fee was left out. The ticket list, CSV export and invoices now share one calculation (`app/billing.py`).
- An invoice created from a ticket, or converted from a quote, marks that ticket as invoiced, so it can't be billed
  again. A quote can't be converted if its work order is already on another invoice, and a voided invoice can't be
  reinstated if its tickets were invoiced again.
- Attaching a ticket to a Paid invoice reopens it as Sent instead of closing the new ticket as paid. Voided invoices
  no longer accept tickets.
- Flat services with extras are one line at the full price, so saving an invoice no longer changes it by a few cents.
- Tax rates must be between 0 and 1 (0.13 is 13%).

### Fixed — sending invoices and quotes
- If the email doesn't go out, including when SMTP isn't set up, you see why and the document stays a Draft. It used to
  say "sent" and mark it Sent. A recurring invoice that can't be emailed stays a Draft and its owner is notified.
- Mail connections time out after 15 seconds. **The mail server's TLS certificate is now verified**: a server with a
  self-signed certificate will be refused.
- An empty `SMTP_FROM` no longer overrides the default sender.

## [1.75.0] — 2026-12-09

### Added — mobile-friendly layout
- The staff app and the client portal now work on phones. Below 768px the sidebar becomes a slide-out menu
  (hamburger button in the top bar; closes on navigation, the backdrop, its close button or Escape), the global
  search moves to its own row, page padding shrinks, and section/settings tab bars scroll sideways.
- Multi-column forms and grids stack (stat rows go two-up), tables scroll sideways inside the page instead of
  widening it, modals fit the screen, and inputs use 16px text so iOS Safari doesn't zoom on focus.
- The portal header wraps its logo, navigation and account buttons. Layout rules live in `src/mobile.css`
  (loaded by both apps); `useIsMobile` drives the drawer. Desktop layout is unchanged.
- Checked at 390px wide in a headless browser across the main staff pages and the portal: no horizontal overflow.

## [1.74.0] — 2026-11-30

### Added — more filters on Leads
- The Leads list has a search box (business, contact, email, phone, address, notes) and filters for status,
  priority, source, outreach channel, category, area and follow-up (overdue, due today, next 7 days, on the
  schedule, none). Filters combine, apply within the Active/Lost/All tabs, show "Showing X of Y", and a
  selection that a filter hides is dropped. Category and area choices come from the leads themselves.
  Filtering is in the browser, like the tabs; the CSV export still exports every lead.

## [1.73.0] — 2026-11-30

### Added — admins are notified of account lockouts
- When a staff account locks (10 wrong passwords, or 5 wrong 2FA codes) every active admin gets an in-app
  notification (`account_locked`) naming the account, how long it is locked and the source IP. It fires once per
  lock, never for unknown emails, and respects `FEATURE_NOTIFICATIONS`. Lockout can be used to deny a victim
  access on purpose, so staff now see when it happens.

## [1.72.0] — 2026-11-30

### Added — 2FA follow-ups
- Optional `TOTP_ENCRYPTION_KEY` (32+ characters) encrypts stored 2FA secrets independently of `SECRET_KEY`, so
  rotating `SECRET_KEY` no longer forces everyone to re-enroll. Unset, behaviour is unchanged. Setting it does not
  lock anyone out: secrets encrypted under `SECRET_KEY` (or any `TOTP_ENCRYPTION_KEY_OLD` value) still decrypt and
  are re-encrypted under the new key the next time the user passes a 2FA check. To rotate, move the current key to
  `TOTP_ENCRYPTION_KEY_OLD` and set the new one. A key shorter than 32 characters stops the app at startup.
- `/auth/me` returns `backup_codes_remaining` (2FA users only) and Settings → Security shows it, with a warning
  at 3 or fewer.

## [1.71.0] — 2026-11-30

### Changed — failing recurring schedules are paused
- A recurring ticket or invoice schedule that failed was retried (and logged) every 5 minutes forever. Each
  failure is now counted (`consecutive_failures`) with the error kept in `last_error`; after 5 failures in a
  row the schedule is paused and every active admin gets an in-app notification. A successful run resets the
  count, and saving the schedule again (PUT) resets it too, which is how you restart a paused one.
- The Recurring lists (tickets and invoices) show "Paused after N failed runs: <error>" under the schedule.
- Migration `0054` adds `consecutive_failures` and `last_error` to `recurring_tickets` and `recurring_invoices`.

## [1.70.0] — 2026-11-30

### Added — more Stripe webhook events
- `charge.refunded` and `charge.dispute.created` notify staff (the invoice creator, or all active admins when
  there is none) that an invoice needs a decision. They deliberately do not touch the ledger or the invoice
  status, because refunds and credit notes are not modelled yet. Stripe retries are de-duplicated; a further
  partial refund (a new cumulative amount) notifies again.
- `checkout.session.expired` clears `stripe_checkout_session_id` on the invoice, but only when it still points
  at the expired session, so a newer session is never wiped.
- Add these three events to the webhook endpoint in the Stripe dashboard. Tests use mocked events only; verify
  against Stripe test mode when Stripe is first integrated.

## [1.69.2] — 2026-11-30

### Security
- Staff sign-in no longer leaks which accounts exist. A locked account used to answer 429 "Too many failed
  sign-in attempts" while an unknown email answered 401, so an attacker could tell valid emails apart. A locked
  account now answers 401 "Incorrect email or password" like any other failure (the password is not accepted
  while locked), and unknown or locked accounts run a dummy bcrypt check so response time stays close to a real
  wrong-password attempt. The per-IP rate limit (429) is unchanged.

## [1.69.1] — 2026-11-30

### Fixed
- `/setup/complete` could create two admins when called concurrently (check-then-insert with no lock). On
  PostgreSQL it now takes a transaction-level advisory lock before the admin check, so the second request
  waits and then answers 409. New PostgreSQL-only test fires 8 simultaneous requests and expects exactly one 201.

### Verified
- Loaded the staff app and the client portal in headless Chromium behind the nginx CSP (setup, login, every
  nav page and ~40 buttons/tabs per page, portal login, forced password change, tickets page): no CSP
  violations and no console errors.

## [1.69.0] — 2026-11-28

### Added — PostgreSQL test coverage and migration safety (#25, #26)
- The whole backend suite can now run against PostgreSQL: set `TEST_POSTGRES_URL` (CI runs it as a second
  job next to the SQLite one, and the release gate waits for both). 936 tests pass on both.
- New `tests/test_postgres_only.py`: migrations upgrade → downgrade to base → upgrade; every migration
  downgrades one step at a time (a failure names the revision); models and migrated schema agree on
  tables and columns; three simultaneous `alembic upgrade head` runs all succeed; the advisory job lock
  excludes a second holder; 20 concurrent ID allocations are unique and gap-free; the database refuses a
  second running timer on a ticket.
- `alembic upgrade head` now takes a PostgreSQL advisory lock, so two containers starting together no
  longer run the same migrations at once (the second waits, then finds nothing to do).

### Fixed
- Migration 0052's downgrade also dropped four indexes owned by earlier migrations, which made a full
  downgrade to base fail at 0028. It now leaves them alone.
- `test_the_code_used_to_enable_cannot_log_in` could fail when the 30-second authenticator window rolled
  over mid-test; it now derives the code from the stored step instead of the clock.

## [1.68.0] — 2026-11-28

### Security — nginx and container hardening (#9, #10)
- **Content-Security-Policy** on the staff app and the portal: scripts, styles, fonts, connections and
  forms only from our own origin (inline styles allowed for React style props), no plugins, no `<base>`,
  `frame-ancestors` self (staff) / none (portal). Possible now that print windows no longer use
  `document.write`. Logos may still load from any http(s) URL.
- **HSTS** is sent when the request arrived over HTTPS (reverse proxy sets `X-Forwarded-Proto: https`).
- **Staff nginx rate limits:** 50 req/s per IP on `/api/` and 5 req/s (burst 20) on sign-in and refresh;
  excess requests get 429.
- Hashed build assets are served with a one-year cache lifetime.
- **Backend container is read-only** apart from the uploads volume and a 1 GB `/tmp` tmpfs; the frontend
  containers are read-only with tmpfs for nginx's cache/run dirs. Process and memory limits on backend
  (`BACKEND_MEM_LIMIT`, default 1g) and nginx; Postgres gets `no-new-privileges` and a process limit.
  Checked on the full stack: startup, migrations, setup, login, ticket and attachment upload.

## [1.67.0] — 2026-11-28

### Security — session revocation and login lockout (#7, #5)
- **Password changes now cut off access tokens at once.** Access tokens carry an issued-at stamp and each
  account records a cut-off; a password change or admin reset, and deactivating an account (staff or portal),
  rejects every access token issued before it — previously they stayed valid for up to 30 minutes.
  A user changing their own password keeps their session: their next request refreshes with the refresh
  token they kept. Tokens issued before this release have no stamp and stay valid until they expire.
- **Per-account login lockout.** 10 wrong passwords in a row lock the account for 15 minutes (HTTP 429);
  the password is not checked while locked, and a correct login resets the counter. Complements the per-IP
  limit, which a slow guess spread across many addresses gets past.
- `POST /auth/2fa/enable` is rate limited (10/min per IP).
- Migration 0053 adds `sessions_revoked_ms` (users, portal users) and `login_failed_attempts` /
  `login_locked_until` (users). Verified on Postgres.

## [1.66.0] — 2026-11-28

### Changed — dependencies (#23)
- Dropped unmaintained `passlib`; passwords and 2FA backup codes are hashed with `bcrypt` directly. Existing
  hashes are plain `$2b$` bcrypt and verify unchanged. Input is truncated to bcrypt's 72 bytes explicitly
  (what passlib did), so long passwords keep working on bcrypt 5; a malformed stored hash is now a failed
  login rather than a 500.
- Bumped `bcrypt` 4.3.0 → 5.0.0, `uvicorn` 0.32.1 → 0.55.0, `alembic` 1.14.1 → 1.20.1, `psycopg2-binary`
  2.9.10 → 2.9.13. Verified on the full Docker stack (migrations, first-run setup, login).
- Confirmed `httpx2` and `pytest` pins are real published versions.
- Deferred: `gunicorn` 27 and SQLAlchemy 2.1 are major jumps.

## [1.65.0] — 2026-11-28

### Changed — database performance (#22, part)
- Migration 0052 adds 32 indexes on foreign keys and filter columns (tickets by client/assignee/status/
  created date/billing status, invoices by client/ticket/status, every ticket/invoice/quote child table,
  refresh tokens, portal accounts, recurring schedules, lead owner). Postgres does not index foreign keys
  by itself, so these lookups and parent-row deletes were sequential scans. Verified on Postgres
  (apply, downgrade, re-apply).
- Dashboard no longer loads every ticket and lead into memory: counts and the status breakdown are
  computed in SQL; only active tickets and leads with follow-ups are loaded.
- Ticket and quick searches treat `%` and `_` literally instead of as wildcards.

## [1.64.0] — 2026-11-28

### Fixed — print windows (#11)
- Invoices, quotes, ticket summaries, forms and template previews no longer use `document.write` on a
  window of our own origin. The HTML opens from a Blob URL with a Content-Security-Policy that forbids
  scripts, plugins, forms and `<base>`; any `<script>` in the markup is also removed. Printing is now
  triggered from the app (`src/printWindow.js`) instead of inline script. A blocked popup no longer throws
  (the ticket print path used to).

### Fixed — appearance and template validation (#18)
- Colours must be hex (`#rgb`, `#rgba`, `#rrggbb`, `#rrggbbaa`); logo/favicon must be empty, an `http(s)`
  URL, or an embedded base64 PNG/JPEG/GIF/WebP/SVG/ICO under 2 MB. Applies to staff, login, portal and
  document branding and to first-run setup. These values were interpolated unescaped into HTML/CSS.
- Custom invoice/quote templates are rejected (422, with the offending text named) if they contain
  `<script>`, `<iframe>/<object>/<embed>/<form>/<base>/<link>/<meta>/<svg>`, inline event handlers,
  `javascript:` URLs, `@import`, or scriptable CSS. Checked on save and on preview.
- Migration 0051 resets any stored colour/logo that would not pass validation to its default.
- The default invoice template no longer loads Google Fonts.

## [1.63.0] — 2026-11-28

### Fixed — inbound email
- Webhook secret is compared in constant time.
- Request bodies over 2 MB are refused (413) and non-object JSON is a 400; the body is read as a bounded stream.
- Subject, sender and body are truncated to column sizes, so an over-long email becomes a ticket instead of
  failing the insert; a failed insert now rolls the session back instead of leaving it broken.
- Automated mail (`Auto-Submitted`, `Precedence: bulk/junk/list`, `X-Autoreply`, mailer-daemon/no-reply
  senders) is ignored, so our own notification emails and out-of-office replies can no longer loop into tickets.
- One sender can create at most 10 new tickets per hour.

### Fixed — client portal tenancy
- The public `/portal/slug/{slug}` route no longer returns `member_ids` (the internal client ids of the whole
  company group). `/portal/auth/me` returns `portal_slugs` and the portal checks the URL against that instead.
- Every portal scoping decision (login, tickets, invoices, checkout return URL) now goes through one helper,
  `_group_ids`; a client with a blank company is never grouped with other blank-company clients.
- First portal tenancy tests (6).

## [1.62.0] — 2026-11-28

### Fixed — invoice correctness
- **Totals no longer trust the client.** A line's amount is now always `qty × unit price`, computed on
  the server; the `amount` the browser sent used to be summed straight into the invoice and quote
  totals, so a stale or tampered value changed what was billed. All money maths is exact cents
  (`Decimal`, half-up) instead of floats. This also fixed **recurring invoices, whose lines were built
  without amounts and so came out at a $0 total**. Applies to invoices and quotes (shared helper).
- **Paid is only reached through payments.** `PUT /api/invoices/{id}` could set any status, so an
  invoice could be marked Paid — closing its tickets and notifying "paid in full" — with no money
  recorded. Paid now needs recorded payments that cover the total (a $0 invoice counts); a Paid invoice
  can only be voided; Draft ⇄ Sent and Void (and reinstating a void invoice) are unchanged. The invoice
  editor no longer offers "Paid" for unpaid invoices and shows the server's reason when a save is refused.
- **Payments keep the invoice consistent.**
  - Deleting a payment on a Paid invoice reopens it (Paid → Sent) and puts its tickets back to
    "invoiced"; editing a Paid invoice's total above what was paid does the same; lowering the total to
    what's already been paid settles it. All of it is recorded in the audit trail.
  - Manual payments over the balance (or on a settled invoice) are refused with a clear message.
  - Voiding an invoice releases tickets it alone was billing, so they can be invoiced again.
  - "Mark all tickets paid" now writes an audit entry per ticket under the admin who did it, and
    skips tickets that are already paid.
  - A dangling `client_id` / `ticket_id` is a 422 instead of a 500.

### Fixed — Stripe
- The webhook credits only sessions Stripe reports as **paid** (a completed session can still be awaiting
  a delayed payment method; `checkout.session.async_payment_succeeded` credits those later), only in the
  configured currency, and each payment intent at most once — a concurrent duplicate delivery that loses
  the race on the unique index is absorbed instead of returning a 500 that Stripe would retry.
- An overpayment, or a payment arriving after the invoice was voided, is still recorded (the money was
  taken) but is flagged in the payment note and as a notification to the invoice's owner, so the excess
  can be refunded.
- Currency is no longer hard-coded: `STRIPE_CURRENCY` (default `cad`) for Checkout and for validating
  the webhook. Checkout amounts use the exact balance in cents (no `0.57 × 100 = 56.99…`).
- Uses `stripe.SignatureVerificationError` (the old `stripe.error` path is deprecated), and database work
  in the webhook runs off the event loop.

### Added
- `backend/tests/test_invoice_integrity.py` (18), 9 Stripe tests in `test_payments.py`, and 4 invoice
  editor tests.

## [1.61.0] — 2026-11-28

### Security — CSV formula injection
- Exports now neutralise cells that spreadsheets would run as formulas: any text cell starting with
  `=`, `+`, `-`, `@`, a tab or a carriage return gets a leading apostrophe, so it opens as plain text.
  Ticket titles, client names, lead data, notes and portal / inbound-email content are all
  attacker-controlled. Plain numbers such as `-50.00` are left alone. Applies to the ticket export, the
  lead export and sample CSV, and all five report exports (new `app/csvutil.py`).
- The lead and materials CSV **imports** strip that apostrophe again, so exporting and re-importing
  our own file round-trips unchanged (a phone number like `+1 514…` doesn't come back with a stray `'`).

### Security — file uploads
- **Content must match the declared type.** The browser-supplied `Content-Type` was trusted, so a
  script or HTML file could be uploaded as `image/png`. Uploads are now verified by their bytes: image
  magic numbers, `%PDF-`, the legacy Office (OLE) header, OOXML zips containing the right part
  (`word/document.xml`, `xl/workbook.xml`, `ppt/presentation.xml`), a real zip for `application/zip`,
  and no NUL bytes for `text/plain`. A mismatch is a 415. Applies to ticket attachments and the
  document library (new `app/uploads.py`).
- **The stored extension comes from the verified type**, never from the client's filename (an upload
  named `evil.html` that really is a PNG is stored as `<uuid>.png`). The name shown to users is stripped
  of path components and control characters and capped at 255 characters.
- **Size limits are enforced while reading** (64 KB chunks, 413 as soon as the limit is passed) instead
  of buffering the whole body first. Also used for the lead / materials CSV imports.
- **No orphaned files**: if saving the database row fails, the file just written is removed; and
  deleting a ticket now removes its uploaded files from disk (they used to stay forever).
- Downloads are sent with `X-Content-Type-Options: nosniff` (as attachments, as before).

### Added
- `backend/tests/test_csv_injection.py` (23) and `backend/tests/test_upload_hardening.py` (58).

## [1.60.1] — 2026-11-28

### Fixed
- **Backups stuck in "running".** A backup interrupted by a crash or restart left its history row
  "running" forever. Manual and scheduled backups now always record an outcome (a crash inside the
  backup marks it failed with the reason), and orphans are cleaned up: a running backup holds the
  cluster-wide `backup` lock, so at startup — and before a manual backup — if the lock is free every
  "running" row is an orphan and is marked failed ("Interrupted: the server restarted or crashed…").
  (On SQLite, which has no cross-process lock, only rows older than 6 h are treated as dead.)
- **Manual and scheduled backups could run at the same time** (and collide on the archive name). Manual
  backups now take the same lock; "Backup now" while one is already running returns 409.
- **Restore left the other workers on stale state.** After a restore only the worker that handled the
  request exited. It now SIGTERMs the gunicorn master so every worker stops and the container's restart
  policy brings the whole server back up (re-running migrations on the restored data). Verified on the
  Docker stack: the container restarted and came back healthy. Outside gunicorn it still just exits.
- **One bad recurring row stopped the rest.** An exception while creating one recurring ticket or
  invoice aborted the whole run, so every later schedule in that run was skipped (and retried the same
  failing row first on the next run). Each row is now isolated: it is rolled back (no half-written
  ticket, no burned number), logged, and the others still fire. The same per-ticket isolation applies
  to SLA-breach notifications, which now commit one ticket at a time.

### Added
- `backend/tests/test_job_hardening.py` (13 tests).

## [1.60.0] — 2026-11-28

### Fixed — duplicate ticket / invoice numbers
- Ticket (`TKT-`), invoice (`INV-`), quote (`QUO-`) and project (`PRJ-`) numbers were "highest
  existing + 1", so two concurrent requests — or a request and a recurring-job run — could pick the
  same number and one would fail on the primary key; an inbound email that hit it was silently lost.
  It also re-issued a number after the newest record was deleted. Numbers now come from per-type,
  per-year counters (`id_counters`, new `app/ids.py`) claimed with one atomic
  `UPDATE … RETURNING`: concurrent callers queue on the row lock, the increment rolls back with a
  failed request (no gaps), numbers are never reused, and a counter is seeded from the highest ID
  already in the table the first time it's used, so existing data needs no conversion. The eight
  copy-pasted generators in `tickets.py`, `invoices.py`, `quotes.py` and `projects.py` are now
  one-liners. Migration `0050` creates the table. Checked on PostgreSQL with 40 simultaneous ticket
  creates: 40 distinct, contiguous IDs.

### Fixed — background jobs running once per gunicorn worker
- Each worker started every loop, so with the default 2 workers a due recurring ticket/invoice, an
  SLA-breach notification or a scheduled backup could be handled twice. Jobs now take a PostgreSQL
  session-level advisory lock (`app/joblock.py`) and a worker that can't get it skips that tick; the
  lock disappears if the process dies. (SQLite — tests and local dev — has one process and always
  runs.) Verified against a real PostgreSQL: a second holder is refused, other jobs aren't blocked,
  and the lock is available again after release.
- The blocking work (database, SMTP, `pg_dump` to the NAS) now runs on a worker thread instead of the
  event loop, so a long backup no longer stalls every request on that worker.
- Scheduled backups are driven by the backup history, not an in-process timer: the loop checks every
  15 minutes and backs up when there's been no successful backup (scheduled or manual) within
  `BACKUP_INTERVAL_HOURS`; a failed attempt is retried after 30 minutes instead of waiting a full
  interval. A restart no longer pushes the next backup a whole interval out, and a fresh install with
  the NAS configured gets its first backup within ~15 minutes.

### Added
- `backend/tests/test_ids.py` (8) and `backend/tests/test_job_lock.py` (14).

## [1.59.0] — 2026-11-27

### Security — rate limiting (behind a proxy)
- Rate limits were keyed on the socket peer, which behind the bundled nginx is always the nginx
  container — so every user shared one bucket (one noisy client could lock everyone out, and an
  attacker was never throttled separately). New `backend/app/ratelimit.py` keys on the real client
  IP: with `TRUSTED_PROXY_COUNT` proxies in front it takes that many entries from the **right** of
  `X-Forwarded-For` (the entries nginx appended); anything a client puts on the left is ignored, so
  spoofing the header doesn't dodge a limit. `docker-compose.yml` sets `TRUSTED_PROXY_COUNT=1` (the
  bundled nginx); add 1 per extra proxy/CDN/tunnel in front of it. Default outside compose is `0`
  (use the socket peer, ignore `X-Forwarded-For`).
- One shared limiter replaces three separate instances (`main.py`, `auth.py`, `portal.py`).
- New limits: `POST /api/auth/2fa/disable` 5/min, `POST /api/backups/restore` 3/min,
  `GET /api/portal/slug/{slug}` 60/min, `POST /api/setup/complete` 10/min, `GET /api/setup/status`
  60/min (login 10/min, 2FA step 10/min and refresh 30/min were already limited).

### Security — two-factor auth
- **Secrets encrypted at rest.** `users.totp_secret` now holds a Fernet token (`enc1:…`, key derived
  from `SECRET_KEY`); a database leak or backup alone no longer yields working authenticator
  secrets. Existing plaintext secrets keep working and are re-encrypted the next time their owner
  passes a 2FA check. Rotating `SECRET_KEY` makes stored secrets unreadable (affected users must
  re-enroll 2FA). `cryptography` is now an explicit dependency.
- **Codes are single-use.** The last accepted 30-second step is stored (`totp_last_step`) and claimed
  with a conditional UPDATE, so a code can't be replayed inside its validity window. The code used
  to enable 2FA can't also be used to log in.
- **Brute-force lockout.** After 5 wrong codes the account's 2FA step is locked for 15 minutes
  (HTTP 429), regardless of which login token or IP the guesses come from. The 5-minute pending
  login token previously allowed unlimited guesses of the 6-digit code.
- **Backup codes can't be double-spent** — consumption is a compare-and-swap on the stored hash list.
- **Disabling 2FA now needs a code** (authenticator or backup) in addition to the password
  (`POST /api/auth/2fa/disable` takes `code`). Settings → Security asks for it.
- The login screen shows the server's lockout message on a 429 instead of "Invalid authentication code."
- Migration `0049` adds `totp_last_step`, `totp_failed_attempts`, `totp_locked_until` and widens
  `totp_secret` to 255 chars (downgrade clears encrypted secrets, so those users re-enroll).

### Added
- Tests: `test_rate_limiting.py` (12), `test_2fa_hardening.py` (17), a login-lockout test, and
  Settings tests for the code field. `tests/conftest.py` resets the shared limiter around every test.

## [1.58.0] — 2026-11-27

### Security
- Sessions are now revoked when credentials change (previously a stolen refresh token survived a
  password change). Refresh tokens are deleted when:
  - a user changes their own password — every *other* session is signed out; the browser sends its
    own refresh token so the current one is kept (`PUT /api/users/me/password` and
    `POST /api/portal/auth/change-password` accept an optional `refresh_token`; without it all
    sessions are signed out),
  - an admin resets a staff user's password (`PUT /api/users/{id}`) or a portal account's
    (`PATCH /api/portal/accounts/{id}`),
  - a staff user is deactivated, via the edit form or `DELETE /api/users/{id}`.
  Access tokens already issued stay valid until they expire (30 min); a deactivated user is blocked
  immediately because the active flag is re-checked on every request.
- Refresh-token rotation is now atomic and single-use. `/auth/refresh` and `/portal/auth/refresh`
  claim the token with a `DELETE` and refuse the request if no row was deleted, so two concurrent
  requests can no longer both mint a new token from the same old one.
- Because of that, the staff and portal browser clients (`src/api/client.js`,
  `src/portal/client.js`) retry a refresh once with the token now in `localStorage` when it is
  refused — so a second tab that loses the rotation race stays signed in instead of logging out.

### Added
- `backend/tests/test_session_revocation.py` (12 tests), `src/__tests__/clientRefresh.test.js`
  (10) and `src/__tests__/passwordChangeApi.test.js` (2).

## [1.57.1] — 2026-11-27

### Security
- Cleared the findings from the new dependency-audit CI job; `npm audit --omit=dev` and
  `pip-audit` now both report no vulnerabilities.
  - `package-lock.json`: `npm audit fix` — `axios` 1.18.1 → 1.21.1, `follow-redirects` 1.16.0 →
    1.16.3, `react-router` / `react-router-dom` 7.18.1 → 7.18.7 (all high severity), plus patch
    bumps to `vite`, `vitest`, `postcss`, `undici`, `nanoid` and others. `package.json` is unchanged.
    One moderate, dev-only advisory remains (vitest 4 is a major upgrade).
  - `backend/requirements.txt`: `pillow` 12.2.0 → 13.0.0 (67 advisories; used by `qrcode` for the 2FA
    QR code) and `python-jose[cryptography]` 3.5.0 → `PyJWT` 2.15.1 (python-jose and its `ecdsa`
    dependency had unpatched advisories). `backend/app/security.py` now uses `import jwt`; token
    format and behaviour are unchanged, so existing sessions stay valid (same HS256 key and claims).

### Added
- `backend/tests/test_jwt_tokens.py` (7 tests) pinning JWT behaviour after the library swap:
  valid, expired, wrong-key, tampered payload, `alg: none`, wrong token type (2FA-pending / portal
  used as access), and garbage / non-numeric `sub` tokens are all handled.

## [1.57.0] — 2026-11-27

### Security
- Backend no longer runs as root. `backend/entrypoint.sh` starts as root only long enough to
  `chown` `/app/uploads` (a named volume — root-owned on new volumes and on installs created
  before this version, which ran as root) and then re-executes itself as the `app` user via
  `gosu`. gunicorn and its workers run as `app` with no capabilities. `user: root` is removed from
  `docker-compose.yml`; the backend image installs `gosu`. Existing uploads are re-owned
  automatically on first start — no manual step.
- Containers are locked down in `docker-compose.yml`: `cap_drop: [ALL]` with only the capabilities
  each service needs (backend: CHOWN, DAC_OVERRIDE, SETUID, SETGID; nginx: CHOWN, SETUID, SETGID,
  NET_BIND_SERVICE) and `no-new-privileges`.
- nginx (`nginx.conf`, `nginx.portal.conf`): `server_tokens off`, `X-Content-Type-Options: nosniff`,
  `X-Frame-Options` (SAMEORIGIN staff / DENY portal), `Referrer-Policy`, `Permissions-Policy`, and
  `X-Forwarded-Proto` on every proxied location. The portal API is rate limited per client IP
  (30 req/s, burst 60, then 429); webhooks are not limited. No CSP yet — that waits on replacing
  the `document.write` print windows.

### Added
- Healthchecks for the `frontend` and `frontend-portal` services.
- CI (`.github/workflows/ci.yml`): `npm run build` step, a non-gating **Dependency audit** job
  (`npm audit --omit=dev --audit-level=high` and `pip-audit`), a **Docker build** job (validates
  `docker-compose.yml` and builds all three production images; gates push-to-main), top-level
  `permissions: contents: read`, a `concurrency` group, CI on PRs to `dev` as well as `main`, and
  JUnit result files uploaded on failure instead of the whole source tree.

### Changed
- Footer is smaller: 42px tall (`FOOTER_HEIGHT`), 11px text, tighter padding.

## [1.56.5] — 2026-11-27

### Fixed
- Added a root `.dockerignore` (`.git`, `.github`, `.claude`, `node_modules`, `dist`, `.env*`,
  `__pycache__`, `.pytest_cache`, `.DS_Store`/`._*`). Previously `COPY . .` copied the host's
  `node_modules` over the image's (so `npm run test:run` in the Docker test stage failed with
  `vitest: Permission denied`) and baked the real `.env` into the builder/test image layers.
  The test stage now runs with the default `CMD`, and neither image contains `.env`.

## [1.56.4] — 2026-11-27

### Added
- `src/__tests__/AppNew.test.jsx` (15 tests) covering the app shell: sidebar groups and items,
  related views living in tabs instead of the sidebar, tab bars per section with the
  `scheduling` / `leads` / `quotes` feature flags and the admin-only Portal tab, no tab bar on
  detail/editor pages, footer content, and the admin-only ticket-delete wiring. Test-only change.

## [1.56.3] — 2026-11-27

### Changed
- Admin-only controls are now hidden from technicians instead of showing and failing with a 403
  (the backend restrictions from 1.52.1 are unchanged): Delete on the invoice list, Record Payment,
  the payment Delete (×) button, "Mark All Tickets Paid", Delete Ticket in the ticket editor, and
  Export CSV on Leads. `AppNew.jsx` passes `isAdmin` to `InvoicesPage`, `InvoiceEditorRoute` and
  `LeadsPage`; the props default to `false`, so a missing prop hides the controls.
- Removed the unused "Total Tickets" / "Resolved / Closed" click handlers from `DashboardPage.jsx`
  (those cards stopped rendering in 1.55.0).

## [1.56.2] — 2026-11-27

### Changed
- Footer (`src/AppFooter.jsx`) is now pinned to the bottom of the window (`position: fixed`) and
  centered over the page content, offset past the sidebar (including when it is collapsed).
  Line 1 reads "Built By: ATechSolutions"; line 2 shows the version with the GitHub link next to
  it (`v1.56.2 · GitHub`). Page content gets matching bottom padding (`FOOTER_HEIGHT`) so the
  footer never covers the last rows.

## [1.56.1] — 2026-11-27

### Added
- Footer now links to the GitHub repo (https://github.com/atechlab-am/dispatch), opening in a new
  tab with `rel="noopener noreferrer"`. URL is the `FOOTER_REPO_URL` constant in `src/AppFooter.jsx`.

## [1.56.0] — 2026-11-27

### Added
- Footer at the bottom of the staff app showing "Created by ATechSolutions" and the running
  version (`src/AppFooter.jsx`, rendered in `src/AppNew.jsx`). The version comes from the new
  `version` field on `GET /api/config` (reads the `VERSION` file), so it needs no GitHub call.
  Staff app only — not shown on the login page or client portal. The attribution text is the
  `FOOTER_CREATED_BY` constant in `AppFooter.jsx`.

## [1.55.0] — 2026-11-27

### Fixed
- Dashboard "My Active Tickets" listed tickets you *created*; it now lists active tickets
  *assigned to you* (`backend/app/routers/dashboard.py`). "Recent Open" is now active tickets not
  assigned to you.
- Dashboard charts were built from the three capped lists on the page, so "Status Breakdown (All)"
  never showed Resolved/Closed and both charts under-counted. The API now returns
  `priority_counts` (active tickets) and `status_counts` (every ticket, incl. On Hold) computed
  over all tickets, and the charts use them.
- SLA Breached / SLA Warning click-through used a client-side date check that ignored paused SLA
  clocks, so the list could disagree with the card. The API now returns `sla_breached_ids` /
  `sla_warning_ids` and the filter uses them.

### Changed
- Dashboard layout (`src/DashboardPage.jsx`): headline row reduced to Active / Urgent / SLA
  Breached / SLA Warning (Total and Resolved/Closed dropped from the page); actionable lists now
  come before the charts; sections grouped as Work / Finance / Customers to match the sidebar;
  grids are responsive (`auto-fit`) instead of fixed 6/2 columns.
- Stat cards are real `<button>`s (keyboard reachable). A failed load shows an inline message
  with Retry instead of a blank page. Data refetches every 2 minutes while the tab is visible.

## [1.54.0] — 2026-11-27

### Removed
- Office UI theme and the topbar "Modern UI / Office UI" toggle. The app now has a single look
  (the former Modern UI). Removed `themeMode` / `toggleThemeMode` from the branding context,
  the Office palette and `[data-theme="office"]` radius overrides (`src/theme.css`), and the
  Office-specific sidebar/topbar styling in `src/AppNew.jsx`. The stored `dispatch-theme-mode`
  browser preference is ignored and cleared on load. The admin sidebar dark/light setting now
  always applies. Earlier changelog entries describing the Office UI are left as history.

## [1.53.0] — 2026-11-27

### Changed
- Navigation restructured: the sidebar is now Dashboard · Tickets · Clients · Billing · Documents ·
  Reports (under Work / Customers / Finance / Files labels), with Docs and Settings pinned below.
  Related views moved to a tab bar above each section's list pages (`src/SectionTabs.jsx`):
  **Tickets** (Tickets · Schedule · Recurring), **Clients** (Clients · Leads · Portal — Portal
  admin only), **Billing** (Invoices · Quotes · Projects). Tabs respect the existing
  `scheduling` / `leads` / `quotes` feature flags. Routes are unchanged, so links and bookmarks
  keep working; the sidebar item stays highlighted on detail pages (e.g. `/tickets/:id`), and the
  tab bar is hidden on editor/detail pages.

## [1.52.2] — 2026-11-27

### Changed
- `src/AppNew.jsx` — sidebar nav is now grouped under small section labels instead of one flat
  list: **Work** (Dashboard, Tickets, Schedule, Recurring Tickets), **Customers** (Clients, Leads,
  Portal), **Finance** (Invoices, Quotes, Projects), **Files** (Documents, Reports). Docs and
  Settings stay pinned at the bottom. Feature flags and admin-only gating are unchanged; the
  collapsed rail shows a thin divider between groups instead of labels. Routes are unchanged.

## [1.52.1] — 2026-11-27

### Security
- `backend/app/backup.py`, `backend/app/routers/backups.py` — restore filename is now validated
  against `dispatch-backup-YYYYMMDD-HHMMSS.tar.gz` (`is_valid_backup_filename`). `POST
  /api/backups/restore` returns 400 for anything else, and `download_backup` raises `ValueError`
  as a second check, so a crafted name can no longer reach other SMB or local paths (path traversal).
- Money and destructive operations are now admin-only (technicians get 403): delete invoice,
  record payment, delete payment, `POST /api/invoices/tickets/mark-paid`, delete ticket, and
  `GET /api/leads/export`.

### Fixed
- `docker-compose.yml` — backend service now passes through `FEATURE_*`, `STRIPE_*`, `PORTAL_URL`,
  `INBOUND_EMAIL_SECRET`, and `SUITE_*_URL`. Previously these were documented in `.env.example`
  but never reached the container, so setting them in `.env` had no effect under Docker. Defaults
  match `backend/app/config.py`.
- `backend/app/email.py` — escape user-supplied ticket title, comment body, and author name
  before interpolating into staff/client notification emails (`notify_ticket_created`,
  `notify_ticket_updated`, `notify_comment_added`), preventing HTML/script injection via
  ticket/comment content.

## [1.52.0] — 2026-08-08

### Added — In-app documentation (`docs/` folder + sidebar Docs page)
- New `docs/` folder: `getting-started.md` (new — first-boot/setup-wizard walkthrough),
  `features.md` (moved from README's Features section, verbatim), `operations.md` (moved from
  the root `setup.md` added earlier this session). README now links out to all three instead of
  inlining the full feature list, and gained a short "Documentation" section.
- Backend: new `GET /api/docs` (list) and `GET /api/docs/{slug}` (content) endpoints
  (`backend/app/routers/docs.py`) — serve the same `docs/*.md` files shipped in the image
  (`COPY docs/ /app/docs` added to `backend/Dockerfile`, same pattern as the existing `VERSION`
  copy). Slugs are a fixed allowlist, not derived from user input — no path-traversal surface.
  Bare-metal installs need no script change: the router walks up from its own file to find
  `docs/` next to `backend/`, same mechanism `version.py` already uses for `VERSION`.
- Frontend: new **Docs** sidebar item (`src/DocsPage.jsx`, any authenticated user — not
  admin-gated) renders the fetched Markdown with a small hand-rolled renderer (headings, bold,
  inline code, fenced code blocks, tables, lists, links) — no new dependency added, since the
  three doc files only use that subset.

### Tests
- `backend/tests/test_docs.py` — list/get shape, 404 on unknown slug, auth required, non-admin
  (technician) can read.
- `src/__tests__/DocsPage.test.jsx` — page list renders, switching pages re-fetches, Markdown
  renders headings/bold/lists/links.
- Not executed in this sandbox — no pip/npm install available. Run before merge:
  `cd backend && python3 -m pytest tests/test_docs.py -v` and
  `npm run test:run -- src/__tests__/DocsPage.test.jsx`.

## [1.51.1] — 2026-08-08

### Added — `setup.md` operations guide
- `.env.example` referenced a `setup.md` for adding an nginx location block for the Stripe
  webhook on existing deployments — that file never existed, and the location block it
  described already ships by default in `nginx.portal.conf`. Removed the stale reference.
- Added `setup.md`: day-2 ops reference (health checks, log locations, common failure modes,
  where data lives) — deliberately not duplicating README's install/update/backup/restore
  content. Linked from the top of `README.md`.

## [1.51.0] — 2026-08-08

### Added — First-run setup wizard: branding step
- De-branding pass removed all hardcoded company defaults, so a fresh install had no way to set
  company name/colors/logo before reaching the (now-generic) app — user has to know Settings
  exists and find the branding screen themselves post-login.
- `SetupPage.jsx` is now a real 2-step wizard: step 1 (admin account, unchanged) → step 2
  (company name, tagline, color palette, logo upload — reuses `UploadButton`/`PRESET_PALETTES`
  from `brandingUpload.jsx`). "Skip for now" available on step 2 to keep defaults.
- Backend: `POST /api/setup/complete` accepts an optional `branding` object and writes the
  `Branding` row (id=1) in the same call as admin-account creation, before the account exists
  to hit the normal admin-gated `PUT /api/branding` endpoint.

### Removed — Passport SSO integration (Dispatch will use standalone auth)
- Deleted `PASSPORT_INTEGRATION.md` (root planning doc) and stripped Passport cross-references
  from `.claude/context/tether_integration_plan.md` and `.claude/context/debranding_checklist.md`.
- No code was ever wired to Passport — this was a planning-only reversal. Dispatch's local
  login/JWT/`RefreshToken` model remains the only auth system.

### Tests
- `backend/tests/test_setup.py` — added tests for branding applied when provided and defaults
  kept when omitted.
- `src/__tests__/SetupPage.test.jsx` — rewritten for the 2-step flow (advance to step 2, submit
  with branding, skip branding, API error still surfaces).
- Not executed in this sandbox — no pip/npm install available. Run before merge:
  `cd backend && python3 -m pytest tests/test_setup.py -v` and
  `npm run test:run -- src/__tests__/SetupPage.test.jsx`.

## [1.50.3] — 2026-08-08

### Fixed — `.env.example` missing `FEATURE_LEADS`
- `FEATURE_LEADS` has been a fully wired feature toggle (`backend/app/config.py`, gated in `backend/app/routers/leads.py` and referenced by `dashboard.py`/`version.py`) but was never added to `.env.example`, so there was no documented way to see or toggle it off without reading the backend source.
- Added `#FEATURE_LEADS=true` to `.env.example`'s feature toggles block, alongside the other `FEATURE_*` vars.

## [1.50.2] — 2026-07-17

### Fixed — Dashboard SLA breach/warning ignored paused SLA clocks
- User-reported bug: a ticket set to "Awaiting Client" (on hold) still showed up under "SLA Breached"/"SLA Warning" on the Dashboard as if its SLA clock were still running, even though `Ticket.sla_paused_at` is set specifically to stop that clock while awaiting the client.
- Root cause: `GET /api/dashboard`'s `breached`/`sla_warning` queries (`backend/app/routers/dashboard.py`) compared `sla_resolution_due` directly against `now` with no `sla_paused_at` check. The SLA breach-notification cron job (`backend/app/tasks.py`) already excludes paused tickets (`Ticket.sla_paused_at.is_(None)`) — the dashboard just never had the same guard.
- Fix: both `breached` and `sla_warning` now exclude tickets with a non-null `sla_paused_at`, matching the existing cron job's logic.

### Tests
- Added `test_dashboard_sla_breach_excludes_paused_tickets` — regression test inserting a breached-but-paused ticket alongside a breached-and-active one, asserting only the active one appears in `sla_urgent`. Full backend suite: 592 passing.

## [1.50.1] — 2026-07-14

### Changed — Suite Switcher: added Folio, Forge, Passvault, Scout
- User has 4 more suite apps beyond Pulse/Tether. Confirmed via AskUserQuestion to keep the same one-named-var-per-app pattern (not switch to a generic combined-list var) even at 6 apps, favoring explicitness/typo-safety over zero-redeploy extensibility.
- New `.env` vars: `SUITE_FOLIO_URL`, `SUITE_FORGE_URL`, `SUITE_PASSVAULT_URL`, `SUITE_SCOUT_URL` — same shape as `SUITE_PULSE_URL`/`SUITE_TETHER_URL` from v1.50.0. `GET /api/config`'s `suite_apps` list now includes any of the 6 that are set. `SuiteSwitcher.jsx` needed no frontend change at all — it already renders whatever list it's given.

### Tests
- Updated the existing "lists configured URLs" backend test to cover all 6 apps; added a new frontend test rendering all 6 to confirm the dropdown isn't hardcoded to two. Full suite: 591 backend (pytest) + 233 frontend (Vitest) passing.

## [1.50.0] — 2026-07-14

### Added — Suite Switcher (first piece of Phase 11 suite integration)
- User request: a way to switch between ATech Solutions suite apps (Pulse, Tether) from Dispatch, Servarr-style (URL + per-app config, no shared auth server).
- Scoped deliberately in two stages after discussion: this release ships the plain-link switcher only. True single sign-on across the suite (shared login, no re-entering credentials per app) was explicitly deferred — it requires matching auth code in Pulse and Tether too (a central identity provider, or a lighter "each app trusts a signed token from its siblings" scheme), not something one app can build alone. Confirmed via AskUserQuestion this is acceptable for now, with real SSO planned as its own future project.
- New optional `.env` vars, one per sibling app: `SUITE_PULSE_URL`, `SUITE_TETHER_URL`. Unset = that app doesn't appear; both unset = the switcher icon doesn't render at all.
- `GET /api/config` gained a `suite_apps: [{name, url}]` field (empty array by default) alongside the existing `FEATURE_*` booleans.
- New `SuiteSwitcher.jsx` — a small grid-icon button in the topbar (next to the theme toggle, not on the logo, so the logo's existing behavior is untouched) opening a dropdown of configured apps as plain `target="_blank"` links. Same click-outside-to-close pattern as the existing `NotificationBell`.
- Deliberately no API keys/tokens in this pass — a link needs none. Keys become relevant for the other two Phase 11 items (Pulse alert webhook, Tether asset lookup), which are separate, not-yet-scoped follow-ups.

### Tests
- 3 new backend tests (`test_config_toggles.py`): empty by default, lists configured URLs by name, omits unset ones. 5 new frontend tests (`SuiteSwitcher.test.jsx`): renders nothing with no apps, dropdown lists links with correct `href`/`target`/`rel`, closes on outside click, closes on link click. Full suite: 591 backend (pytest, up from 588) + 232 frontend (Vitest, up from 227) passing.
- Not visually verified in a live browser in this pass (none available in this environment) — verified via tests, a clean production build, and code review against the existing `NotificationBell` pattern it mirrors.

## [1.49.0] — 2026-07-14

### Added — Client detail pages
- User request: clicking a client on the Clients tab should open a dedicated page with all its information, like a ticket does — not expand inline in the table.
- New route `/clients/:clientId` (`ClientDetailPage`, exported from `ClientsPage.jsx` alongside the list page) — clicking a business (company) row or a residential row now navigates there instead of toggling an inline accordion. Confirmed via AskUserQuestion that both business and residential rows should get this treatment, and that a business's contacts stay as an inline-editable table on the company's own page rather than becoming their own separate pages.
- Business detail page: company info (`EditBusinessForm`, always in edit mode — no separate read-only view needed on a dedicated page), the ticket/invoice summary previously only visible on inline-expand (`GET /clients/company-summary`), and a contacts table (add/edit/delete) scoped to that company.
- Residential detail page: a single editable record (name, email, phone, address, notes).
- Both pages get a Statement button, a Portal Access deep-link (admin only), and a Delete button with the header/back-button layout matching the ticket detail page's own header.
- New `GET /clients/{id}` API wrapper (`getClient`) — the backend endpoint already existed; only the frontend wrapper was missing. Fetches by ID on mount (same pattern as `TicketEditorRoute`), so the page works correctly on a direct link or hard refresh, not just when navigated to from an already-loaded list.
- The Clients list page's rows are now simple clickable links — all the inline expand/edit state (business header accordion, residential row accordion) was removed from `CompanyGroup`/`ResidentialRow` and consolidated into the new detail page instead.
- Both themes verified: no new hardcoded colors or corner-radius values were introduced — everything routes through the existing `brand`/`var(--dispatch-*)` tokens and the `.dispatch-pill` class, consistent with the rest of the app.

### Tests
- Rewrote `ClientsPage.test.jsx` for the new navigation-based flow: list rows navigate (not expand), the detail page's business/residential branches, SLA tier show/hide/edit, company-summary aggregation, Portal Access admin-gating, and delete-then-navigate-back-to-list. 12 tests (up from 7), all passing. Full suite: 588 backend (pytest) + 227 frontend (Vitest) passing.
- Not visually verified in a live browser in this pass (none available in this environment) — verified via the full test suite, a clean production build, and manual review of every touched file against the established color/radius/pill token conventions; recommend a quick visual check of both themes before relying on it.

## [1.48.4] — 2026-07-14

### Fixed — `upgrade.sh`: real-world run against legacy `docker-compose` 1.29.2 surfaced 3 more bugs
- User ran the script on their actual server (legacy `docker-compose==1.29.2`, the true EOL Python binary) and hit a chain of failures: a Docker-socket permission error (host issue — their user wasn't in the `docker` group, fixed by re-running with `sudo`), then `config --images` printing usage text instead of image names, then `git pull` failing under `sudo` with an SSH publickey error.
- **`--images` unsupported by docker-compose 1.29.2**: confirmed from the pasted output — the flag isn't recognized on that build (prints `config`'s help text and falls through). Added a fallback: derive image names by normalizing the project directory name and probing both naming conventions Compose has used (`<project>-<service>` for v2, `<project>_<service>` for legacy v1) via `docker image inspect`, only used when `--images` returns nothing.
- **`git pull` under `sudo`**: running the whole script with `sudo` (needed for Docker socket access) meant `git pull` ran as root, which has no access to the invoking user's SSH agent/keys — `git@github.com: Permission denied (publickey)`. Fixed by running `git pull` as `$SUDO_USER` via `sudo -u` when the script itself is under `sudo`, while Docker commands stay as root.
- **buildx download failure not caught cleanly**: the pasted log showed `curl: (23) Failure writing output to destination` immediately followed by `Installed buildx v0.35.0.` — a stale binary from an earlier failed attempt likely masked the real failure. The `curl` download's exit status is now checked explicitly (`if ! curl ...`) with a clear error message (disk space / write-access hint) instead of only relying on `set -e` propagating through a multi-line pipe.
- Also caught and fixed a real bug of my own while writing the project-name fallback: `tr -c 'a-z0-9' '-'` was converting the directory name's trailing newline (present mid-pipe before command substitution strips it) into a stray trailing `-`, corrupting every derived image name (`dispatch-` instead of `dispatch`). Fixed with a trailing `sed 's/-*$//'`; verified the exact fix against the real repo directory name before and after.

### Tests
- Shell script — verified via `bash -n`, and directly tested three of the riskiest pieces standalone against real values: the project-name normalization (confirmed the newline bug, confirmed the fix), the derived image-name construction for all three services, and the `--images` command as run against this sandbox's Compose v2 install (still works, confirming the fallback only activates when it's genuinely unavailable). The legacy-binary failure paths, the `sudo -u $SUDO_USER git pull` path, and the buildx-download-failure path were not exercised against a real legacy `docker-compose` host in this pass (none available in this environment) — this is now the third round of fixes surfaced by real runs on the affected server, so a final live verification there remains the important next step before treating this as fully done.

## [1.48.3] — 2026-07-14

### Fixed — `upgrade.sh`: works with the legacy `docker-compose` binary too
- User report: on their Linux server, `docker compose` (v2, no hyphen) is unrecognized — only the legacy standalone `docker-compose` binary is installed.
- The script now detects which form is actually available at startup (`docker compose version` first, falling back to `command -v docker-compose`) and uses that consistently via a `$DC` variable, instead of hardcoding `docker compose` everywhere and breaking on hosts that only have the legacy binary. Exits with a clear error if neither is found.
- `docker compose ps --format json` is a v2-only flag the legacy binary doesn't support — the health-check loop now checks for it once up front and falls back to plain-text `grep`-for-"unhealthy"/"starting" parsing (the same approach already used by `scripts/linux/install.sh`) when it's unavailable, rather than failing outright on legacy installs.
- This repo's other scripts (`scripts/linux/install.sh`, `scripts/linux/update.sh`, etc.) still assume Compose v2 only and explicitly error out if it's missing — `upgrade.sh` is now the more portable one of the two, since it's the script most likely to run unattended against whatever happens to be installed on a given server.

### Tests
- Shell script — verified via `bash -n` and by directly testing the bash word-splitting behavior of an unquoted `$DC` variable (confirmed `docker` and `compose` split into two separate argv words when `$DC="docker compose"`, as needed for the substitution to work). The legacy-binary code path (`docker-compose` invocation, plain-text health-check fallback) was not exercised end-to-end — no host with the legacy binary available in this environment — recommend a real run on the affected server.

## [1.48.2] — 2026-07-14

### Changed — `upgrade.sh`: buildx auto-install, hostname/IP in the summary instead of localhost
- User follow-up on v1.48.1: (1) `localhost` in the final summary isn't useful when checking the deploy from another machine — wanted the server's actual hostname and LAN IP instead; (2) the legacy-builder deprecation warning seen in an earlier build log needs a real fix, not just quieter output.
- **buildx**: root-caused the deprecation warning — `docker compose build` silently falls back to the old, non-BuildKit builder when the `buildx` CLI plugin isn't installed, rather than erroring. The script now checks `docker buildx version` up front and, if missing, downloads and installs the official release binary into `~/.docker/cli-plugins/` automatically (detects amd64/arm64, fails with a clear manual-install link if the architecture is unsupported or the download fails) — no more silent fallback to the deprecated path. Also sets `DOCKER_BUILDKIT=1` explicitly.
- **Addresses**: replaced both `http://localhost` URLs with four — hostname and LAN IP, for both the Staff app and Client Portal. Hostname via `hostname -f` (falls back to bare `hostname`); LAN IP via `hostname -I` (Debian/Ubuntu default) with an `ip route get 1.1.1.1` fallback for systems where that's unavailable.

### Tests
- Shell script — verified via `bash -n` and by exercising the riskiest new pieces standalone: confirmed the `if [ -n "$VAR" ]; then ...; fi` guards around the optional IP lines don't trip `set -e` when the variable is empty (a bare `[ ... ] && echo` chain would have), and confirmed the hostname-fallback logic resolves correctly. The buildx download/install path and the Linux-specific `hostname -I`/`ip route` calls were not exercised end-to-end (no Linux Docker host available in this environment) — recommend a real dry run on the target server.

## [1.48.1] — 2026-07-14

### Changed — `upgrade.sh`: recoverable rollback, quiet builds, health summary with URLs
- User request: keep the previous build around for recovery instead of deleting it, make the build output quiet-but-visible (progress bar, not a wall of `pip`/`npm`/`apt-get` logs), and print "open at this address" URLs once everything is confirmed healthy.
- **Recovery point**: before rebuilding, the script now tags the current `backend`/`frontend`/`frontend-portal` images as `:previous` (`docker tag`, not a copy — cheap, no extra disk). It no longer runs `docker image prune -f` (which was deleting the just-superseded image the moment the new one replaced its `:latest` tag) — only `docker builder prune -f` still runs, since that only clears intermediate build-cache layers, not the tagged images themselves. The final summary prints the exact `docker tag ... :previous ... :latest` + `docker compose up -d` commands to roll back.
- **Quiet builds**: sets `BUILDKIT_PROGRESS=tty` (and `COMPOSE_PROGRESS=tty`) before building. BuildKit falls back to verbose plain-text output when it can't detect an interactive terminal — exactly what happens running this script over SSH or through `tee`/a log file — so this forces the normal compact progress-bar UI back on regardless of how the script is invoked.
- **Health-checked summary**: replaced the old blind `sleep 5` with a poll loop (up to 60 × 2s) reading `docker compose ps --format json` (parsed via a small inline `python3` snippet, tolerant of both the NDJSON and JSON-array output shapes different Compose versions emit) — waits until every service reports `healthy` or has no healthcheck defined. Prints the Staff app (`http://localhost`) and Client Portal (`http://localhost:$PORTAL_PORT`, read from `.env`, defaulting to 8080) URLs at the end, alongside the health status and rollback instructions.
- Image names (`dispatch-backend` etc.) are resolved via `docker compose config --images` rather than hardcoded, since Compose's project-naming convention (hyphen vs. underscore) varies by version/config and hardcoding it risked silently no-op'ing the recovery-tag step on a server using a different convention than assumed.

### Tests
- Shell script — no automated test suite for these; verified via `bash -n` syntax check and by exercising the image-name resolution (`docker compose config --images`) and the Python health-parsing snippet standalone against synthetic NDJSON/array input covering the healthy, unhealthy, and no-healthcheck cases. Not run end-to-end against a live Docker daemon in this pass (none available in this environment) — recommend a real dry run before relying on the rollback path in production.

## [1.48.0] — 2026-07-14

### Changed — Both themes are now centrally editable from one file (follow-up to v1.46.0/v1.47.0)
- User request: "I don't want the themes to be baked in — I want them to be easy to modify without having to modify so many files." Previously only Office's corners were centrally overridable (via the `!important` trick from v1.47.0); Modern's corner radius was still ~330 hardcoded pixel numbers scattered across 26 files, so restyling Modern meant hunting through every page component.
- **New mechanism**: every structural `borderRadius` in every page now references one of three shared CSS custom properties directly — `borderRadius: "var(--dispatch-radius-sm/md/lg)"` — instead of a literal pixel number. `src/theme.css` defines what those three sizes mean per theme (Modern: 6/8/12px; Office: 2/2/2px, i.e. flat). Changing either theme's corner feel going forward means editing the 6 numbers in `theme.css`, not touching any `.jsx` file. This mirrors the existing color mechanism (`--dispatch-bg/surface/border/primary/font` in `branding.jsx`), so both themes' entire look — color, font, and now radius — lives in the same two small, central places.
- ~330 individual `borderRadius: N` sites across 26 files were bucketed by their original pixel value (2–5px → sm, 6–9px → md, 10–14px → lg) and rewritten to the matching var. Pills, badges, dots, and avatars (the ~67 sites marked `.dispatch-pill` in v1.47.0) are untouched — they keep their fixed round shape in both themes, since a status pill or avatar circle shouldn't flex with the corner-sharpness setting.
- **`LoginPage.jsx` was deliberately excluded** and reverted back to its original fixed `borderRadius: 2` — it's a pre-authentication screen with its own permanently Office-styled `brand` object (predating the theme toggle, and conceptually shouldn't track a logged-in user's preference before any session exists), consistent with why it was already excluded from the earlier color-theming pass.
- Also cleaned up 3 leftover `isOffice ? 2 : radius.sm` ternaries in `AppNew.jsx` (the app shell) left over from v1.47.0's initial implementation, simplifying them to the same `var(--dispatch-radius-sm)` reference — and removed the now-unused `isOffice` prop that was only ever threaded into `NavItem` for that ternary.

### Tests
- No new tests — pure CSS-variable/value substitution with no new logic branch. Verified via the full existing suite (588 backend + 222 frontend, unchanged pass count — zero regressions from ~330 value substitutions across 26 files) plus a clean production build.
- Same caveat as v1.46.0/v1.47.0: not visually verified in a live browser in this pass (none available in this environment) — spot-checked the bucket assignment against a sample of stat cards, badges, buttons, and progress bars across multiple files and confirmed each landed in a sensible size bucket, but recommend a visual pass over both themes before relying on it.

## [1.47.0] — 2026-07-14

### Added — Office UI now sharpens corners app-wide (follow-up to v1.46.0)
- v1.46.0 scoped the Office UI toggle to colors and typography only, deliberately leaving corners rounded — `border-radius` was hardcoded as raw pixel numbers in ~450 individual places across 26 files with no shared token, and a blind rewrite risked breaking pill-shaped badges/dots/avatars that must stay round. This release completes that scope.
- **Mechanism**: this app has no global stylesheet at all (every style is inline `style={{...}}`), and inline styles always beat a normal CSS rule — so a lightweight per-file token swap (like the color work in v1.46.0) wasn't possible for radius, which varies per element rather than being one shared value. Added a new `src/theme.css` (imported only in the staff app's entry point, not the portal) with a single rule: `[data-theme="office"] :not(.dispatch-pill) { border-radius: 2px !important; }` — `!important` is the one mechanism that legitimately outranks an inline style. `branding.jsx`'s `applyThemeVars()` now also sets `data-theme` on `<html>` to drive it.
- **67 pill/circle/dot elements** (status badges, priority dots, avatars, the notification bell's count badge, filter-pill buttons) across 19 files were marked with a `.dispatch-pill` class specifically so the blanket rule exempts them and they stay round in both themes, matching their usual shape.
- Scoped and executed as a single pass across all 26 files after evaluating (and ruling out) two alternative approaches: a full per-value `isOffice ? 2 : N` ternary rewrite (touches ~390 individual call sites, requires threading `useBranding()` into 24 files that don't have it), and a CSS-attribute-selector approach without `!important` (doesn't work — inline styles always win).

### Tests
- No new tests added — this is a pure CSS/JSX-attribute change with no new logic branch to unit test; verified via the full existing suite (588 backend + 222 frontend, unchanged pass count) plus a clean production build showing the new `main.css` asset only in the staff bundle, not the portal bundle.
- Same caveat as v1.46.0: not visually verified in a live browser in this pass (none available in this environment) — recommend a visual check of both themes, especially the pill/badge exemptions, before relying on it.

## [1.46.0] — 2026-07-13

### Added — Office UI toggle
- User request: a Microsoft/Office 365-style theme for the whole app, matching the existing Login Page's look, toggleable from the app itself.
- New topbar button ("Office UI" / "Modern UI") switches the entire app shell and every page between the app's existing card-based Modern look and a new Office theme — Segoe UI, neutral `#F3F2F1` canvas, sharp 2px corners, flat Fluent-style sidebar (colored left-accent-bar for the active nav item instead of a filled pill). Personal, per-browser preference saved to `localStorage` — not shared company branding, and it composes with (doesn't replace) the admin-configured primary/accent colors from Settings → Appearance.
- Mechanism: extended the existing CSS-custom-property pattern already used for font colors (`--dispatch-text`/`--dispatch-muted`) with four new vars — `--dispatch-bg`, `--dispatch-surface`, `--dispatch-border`, `--dispatch-primary`, `--dispatch-font` — applied to `document.documentElement` and read by every page's local `brand` object. All 16 page-level components (`App.jsx`, `ClientsPage.jsx`, `DashboardPage.jsx`, `LeadsPage.jsx`, etc.) already had an identical `brand = { blue, accent, bg, surface, border, ... }` shape copy-pasted per file — swapped the four color fields to reference the new vars, so one toggle now retheme's the whole app without needing per-page logic.
- Scoped deliberately to colors + typography, not corner radius: `borderRadius` is hardcoded as raw pixel numbers in hundreds of individual places across every page with no shared token, so a safe app-wide "sharp corners everywhere" rewrite wasn't attempted in this pass — Office mode keeps the app's existing rounded corners outside the sidebar/nav (which do go sharp). A page-by-page sharp-corner pass is a natural, separately-scoped follow-up.
- `LoginPage.jsx` is unchanged — it already is the Office look natively and renders before the branding/theme context exists.

### Tests
- 5 new frontend tests (`branding.test.jsx`): defaults to Modern UI, toggling applies the Office CSS vars, toggling back restores Modern's vars, the choice persists across a remount (localStorage), and an invalid/corrupt stored value falls back to Modern rather than throwing. 3 existing tests updated to assert the new `var(--dispatch-primary)` value instead of a hardcoded resolved RGB, now that the selected-pill color is theme-aware. Full suite: 588 backend (pytest) + 222 frontend (Vitest) passing.
- Not independently verified in a live browser in this pass (no browser tooling available in this environment) — verified via full test suite, a clean production build, and manual code review of every touched file; recommend a quick visual check of the toggle in your own browser before relying on it.

## [1.45.2] — 2026-07-13

### Fixed — Bare-metal Linux installer still pinned Node.js to v20
- The Docker builds and CI (`Dockerfile`, `ci.yml`) were already on Node 24, but `scripts/linux/install-bare-metal.sh`'s NodeSource fallback (used when the distro's default `nodejs` package is too old for Vite 6+) was still installing/accepting Node 20 — the only remaining place in the repo pinned to the older version. The Windows bare-metal script already tracks current LTS automatically via `winget`'s `OpenJS.NodeJS.LTS` package, so it needed no change.
- Bumped both the apt and dnf NodeSource setup URLs (`setup_20.x` → `setup_24.x`) and the version-check gate (`>= 20` → `>= 24`) so a fresh bare-metal install matches the same Node version used everywhere else in the stack.

## [1.45.1] — 2026-07-13

### Fixed — Cleared a stray build warning
- User report: docker build/upgrade logs showed a `whatwg-encoding@3.1.1` deprecation warning.
- Root cause: a transitive dependency of `jsdom` (test-only, never bundled into the app that ships to users). Bumped `jsdom` 25.0.1 → 29.1.1 in `package.json`/`package-lock.json`, which drops `whatwg-encoding` entirely. Verified full frontend suite (217 tests) and production build output are unaffected before committing.
- Reviewed the other three warnings in the same log (`pip install` as root during the Docker build, `npm` install-script allowlist notice for `esbuild`, `npm` version notice) and confirmed none indicate an actual problem: the production image switches to a non-root user before running, and the other two are informational only — left as-is.

## [1.45.0] — 2026-07-13

### Added — Dashboard now shows Leads stats
- User request: the Dashboard covered tickets/quotes/invoices but had no visibility into the sales pipeline at all — checking lead status required opening the Leads tab every time.
- New "Leads" section on the Dashboard (shown when `FEATURE_LEADS` is enabled and there's at least one lead): stat cards for Total/Active/Won/Lost leads (clickable, navigate to the Leads page), a pipeline-by-stage bar chart (New/Contacted/Qualified/Proposal/Won/Lost), and a "Leads to Follow Up" list — leads with Follow-up scheduled checked (from v1.43.0), overdue ones sorted to the top, then soonest-due.
- Backend: `GET /api/dashboard` gained `lead_stats`, `lead_pipeline`, and `leads_follow_up` fields, computed the same way the existing Quote→Ticket→Invoice funnel is gated on its own feature flag (`FEATURE_QUOTES`) — these are gated on `FEATURE_LEADS` and come back as empty lists when the feature is off, so the frontend section simply doesn't render rather than needing a separate disabled-state check.

### Tests
- 5 new backend tests (`test_dashboard.py`): lead stats/pipeline/follow-up present in the response shape, pipeline counts match stage moves, follow-up list only includes `follow_up_scheduled` leads and sorts overdue first, and everything comes back empty when `FEATURE_LEADS` is off. 5 new frontend tests (`DashboardPage.test.jsx`): section renders with data, hides with no lead data, hides when the feature flag is off, and a stat card click navigates to `/leads`. Full suite: 588 backend (pytest) + 217 frontend (Vitest) passing.

## [1.44.1] — 2026-07-13

### Fixed — Leads table columns couldn't be resized and the horizontal scrollbar never appeared
- User report: with 14 columns (Priority through Notes) plus checkbox/actions, the Leads table always squeezed every column to fit the viewport width instead of letting the user scroll sideways or resize a column that needed more room (e.g. Notes, Email).
- Root cause: the `<table>` was `width: "100%"` with no per-column widths, so the browser always shrank columns to fit rather than ever growing past the wrapper and triggering `overflow: auto`'s scrollbar.
- `LeadsPage.jsx`: each column now has an explicit pixel width held in state (`colWidths`), initialized from a per-column default; the table uses `table-layout: fixed` and `width: max-content` (not `100%`) so it can exceed the wrapper's width. Each header gained a drag handle on its right edge (`onMouseDown` → tracks `mousemove`/`mouseup` on `document`) that resizes just that column, clamped to a 60px minimum; dragging the handle no longer also triggers the column's sort-on-click. Cells got `title=` tooltips and ellipsis truncation so a narrowed column still shows the full value on hover.

### Tests
- 3 new frontend tests (`LeadsPage.test.jsx`): wrapper allows horizontal overflow, dragging a resize handle widens the column, and the handle doesn't trigger a sort. Full suite: 583 backend (pytest) + 213 frontend (Vitest) passing.

## [1.44.0] — 2026-07-13

### Added — New Ticket modal collects more up front
- User report: the quick "+ New Ticket" modal only asked for Type, Title, Client/Contact, and Priority — everything else (description, assignee, and the new Work Location/Needs Scheduling fields from v1.43.0) had to be filled in after creation by opening the full ticket editor.
- The modal now also collects **Description** (optional multi-line text), **Assigned Technician** (same dropdown as the full editor), and **Work Location / Needs Scheduling** (same Scheduling section and Remote-auto-defaults-Needs-Scheduling-to-No-on-creation behavior as the full editor). No backend changes — `POST /api/tickets` already accepted `description`, `assigned_to`, `work_location`, and `needs_scheduling`, they just weren't being sent from this entry point.
- `NewTicketModal` is now an exported component (`src/App.jsx`), following the same pattern as `TicketList`/`TicketEditor`, enabling direct component testing without booting the full app/auth flow.

### Tests
- 4 new frontend tests (`NewTicketModal.test.jsx`): description/assignee/scheduling fields reach `onCreate`, Remote auto-unchecks Needs Scheduling, manual re-check after Remote still works, Create Ticket stays disabled until a title is entered. Full suite: 583 backend (pytest) + 210 frontend (Vitest) passing.

## [1.43.0] — 2026-07-13

### Added — Scheduling controls for remote tickets and lead follow-ups
- **Tickets**: new independent "Work Location" (On-Site / Remote) and "Needs Scheduling" fields in a new Scheduling section of the ticket editor. Work Location is purely descriptive; Needs Scheduling is what actually controls whether the ticket shows up in the Schedule tab's "Unscheduled Tickets" sidebar — a remote ticket may still need a call booked, so the two are deliberately decoupled. Picking Remote auto-defaults Needs Scheduling to No, but only at ticket-creation time; editing Work Location on an existing ticket never silently overrides an already-set Needs Scheduling value.
- **Leads**: new "Follow-up scheduled" checkbox next to the existing Follow-Up Date field. When checked, the lead appears in a new "Leads to Follow Up" section of the Schedule tab's sidebar and can be dragged onto the calendar grid just like a ticket, creating a real appointment — rendered in a distinct color from ticket appointments so the two are visually separable at a glance.
- **Schema**: the `Appointment` table's `ticket_id` is now nullable and a new nullable `lead_id` was added, with a check constraint enforcing exactly one of the two is set (never both, never neither). This gives tickets and lead follow-ups one shared calendar/grid instead of a separate table per type. Migration `0047`.

### Tests
- 4 new backend tests (ticket `work_location`/`needs_scheduling` defaults and roundtrip, unscheduled-sidebar filter respecting `needs_scheduling`), 3 new backend tests (lead `follow_up_scheduled` defaults, roundtrip, list filter), 6 new backend tests (lead-based appointment create/validate-exactly-one/404/list/delete/reschedule). 5 new frontend tests (ticket editor Scheduling section + auto-default-on-creation-only behavior), 2 new frontend tests (LeadModal checkbox), 3 new frontend tests (SchedulePage leads sidebar, lead drag-drop, distinct appointment color). Full suite: 583 backend (pytest) + 206 frontend (Vitest) passing.

## [1.42.2] — 2026-07-13

### Fixed — Resolved/Closed tickets lingered in the Schedule tab's "Unscheduled Tickets" sidebar
- Reported: finished tickets with no appointment kept showing up as "unscheduled" work on the Schedule page indefinitely.
- The sidebar's ticket fetch (`listTickets({ has_appointment: false, ... })`) had no status filter at all, so any ticket without an appointment appeared there regardless of status — including ones already Resolved or Closed, which aren't outstanding work needing a visit. Now filtered to `status: "Active"` (Open/In Progress/Awaiting Client), reusing the same alias added in v1.42.0.

### Tests
- New frontend test confirming the Schedule page's ticket fetch includes `status: "Active"`. Full suite: 571 backend (pytest) + 196 frontend (Vitest) passing.

## [1.42.1] — 2026-07-13

### Fixed — Tickets list/board "Total Revenue" and per-ticket dollar amount always showed $0
- Reported: logging hours on a ticket (e.g. 0.5h at $110/hr) correctly showed the $55 total in the ticket editor, but the Tickets tab's list view still showed $0 for that ticket and in "Total Revenue."
- Root cause: the ticket list endpoint's lightweight response (`TicketListItem`) never included `service_lines`/`hour_logs`/`materials_used` at all — by design, to keep a 25-ticket page light — but the frontend's dollar-total calculation was written assuming those arrays would be present, so it silently computed `$0` from arrays that were always empty in this view. This had nothing to do with invoicing status; the total was always meant to be computed live from logged hours/services/materials, not gated on creating an invoice.
- `GET /api/tickets` now precomputes each ticket's total server-side (reusing the existing `_ticket_total()` helper, previously only used for audit-log price-change detection) and returns it as a new `grand_total` field, eager-loading the three relationships in 3 batched queries via `selectinload` rather than one query per ticket per relationship. The frontend now reads `grand_total` directly instead of recomputing from arrays that were never sent.

### Tests
- New backend test confirming a ticket with a 0.5h/$110 hour log returns `grand_total: 55.0` from the list endpoint, and a new frontend test confirming the list view renders `$55.00` (not `$0.00`) for the same shape of data the real endpoint now returns. Full suite: 571 backend (pytest) + 195 frontend (Vitest) passing.

## [1.42.0] — 2026-07-13

### Changed — Tickets, Invoices, and Quotes now default to "Active" instead of "All"
- All three list views previously loaded with every record shown regardless of status, requiring a manual filter click every time to see just what still needs attention. They now default to a new "Active" filter pill (shown first, before "All"):
  - **Tickets**: Open, In Progress, Awaiting Client — matches the Dashboard's existing definition of active work (deliberately excludes On Hold as well as Resolved/Closed). The same set now backs a shared `ACTIVE_TICKET_STATUSES` constant (`backend/app/models/models.py`), replacing a locally-duplicated copy in `dashboard.py`.
  - **Invoices**: Draft, Sent — excludes Paid and Void.
  - **Quotes**: Draft, Sent — excludes Approved, Rejected, and Expired.
- "All" is still one click away and behaves exactly as before. Backend list endpoints accept `status=Active` as a special multi-status alias (in addition to exact single-status matches), so pagination/totals stay accurate server-side rather than being filtered client-side.
- `App.jsx`'s `TicketList` is now a named export, enabling direct component testing without needing to boot the full app/auth flow — closes a real test-coverage gap (no test file previously covered the ticket list view at all).

### Tests
- 3 new backend tests (one per domain, confirming the Active alias includes/excludes the right statuses) and 8 new frontend tests (Invoices, Quotes, and a new `TicketList.test.jsx`) confirming the Active pill is selected by default and that switching pills calls through correctly. Full suite: 570 backend (pytest) + 194 frontend (Vitest) passing.

## [1.41.3] — 2026-07-13

### Added — automatic GitHub Releases on every dev → main deploy
- After tests pass and `dev` is pushed to `main`, CI now creates a git tag (`v<VERSION>`) and a GitHub Release titled the same, with the release notes auto-extracted from the matching `## [x.y.z]` section of `CHANGELOG.md`.
- Idempotent: if a push to `dev` didn't bump `VERSION`, the tag already exists and the job skips cleanly instead of failing or creating a duplicate/empty release.

## [1.41.2] — 2026-07-13

### Fixed — Save button changed color as you edited a branding panel's Primary Color
- Reported: changing the Primary Color in Settings → Quote/Invoice PDFs made the "Save Changes" button itself change color, which read as a bug rather than the intended live-preview touch it originally was.
- The Save button's `background`/`boxShadow` was bound to the in-progress `primary_color` form value in all four branding settings panels (Appearance, Login Page, Client Portal, Quote/Invoice PDFs) — now a fixed neutral blue in all four, consistent with the Close/Cancel button's fixed styling.

## [1.41.1] — 2026-07-13

### Fixed — font color wasn't actually customizable on Quote/Invoice PDFs
- Body text, muted/secondary text, and header text-on-color were still hardcoded hex values in the invoice/quote PDF and email templates, even though the v1.41.0 "full layout control" pass added font *size* controls — color was missed.
- Added `text_color`, `muted_color`, and `on_color_text` to `DocumentBranding` (migration 0046) and a new "Font Colors" section in Settings → Quote/Invoice PDFs, mirroring the existing Login Page/Client Portal font color pattern. Applied to both PDFs and the emailed versions of invoices/quotes; added as new `{{placeholder}}`s for custom templates too.

### Tests
- 5 new backend tests (defaults, update, PDF-content assertions for both invoice and quote) and 1 new frontend test. Full suite: 567 backend (pytest) + 189 frontend (Vitest) passing.

## [1.41.0] — 2026-07-13

### Added — full layout control over Quote/Invoice PDFs
- **Font size controls** — Settings → Quote/Invoice PDFs now has sliders for header/logo, body text, table header, and totals font sizes, applied directly to the built-in PDF layout.
- **Custom HTML templates** — an "Advanced" section lets you fully replace the built-in invoice or quote layout with your own raw HTML, using `{{placeholder}}` substitution (`{{company_name}}`, `{{invoice_id}}`, `{{lines_html}}`, `{{total}}`, etc. — a full reference list is shown in the editor). Invoice and quote templates are independent and each optional; when off, the built-in layout (with your font-size/color settings) is used as before.
- **Safety net**: saving a custom template with an unknown `{{placeholder}}` is rejected up front with a specific error (e.g. "Unknown placeholder(s): foo") — a broken template can never be saved and can never break a real invoice/quote send. A **Preview** button renders the template against realistic sample data in a new tab before you save, so you can iterate safely.
- Backend: `_build_invoice_html`/`_build_quote_html` were split into a shared context-builder (the `{{placeholder}}` -> value map) and a template string, so the built-in layout and any custom template are always fed the exact same data. New `app/document_branding.py::render_template()` does safe regex-based substitution — deliberately not `str.format()`, which would choke on the stray `{`/`}` in ordinary CSS.
- New `GET /api/document-branding/placeholders` (reference list) and `POST /api/document-branding/preview/{invoice,quote}` (render-only, no save) endpoints.
- New `document_branding` migration (0045) adding `font_size_*`, `use_custom_*_template`, and `custom_*_template` columns.

### Tests
- 13 new backend tests (font-size persistence/validation, custom-template save-time validation, real PDF override when enabled, fallback to default when disabled, preview endpoints) and 6 new frontend tests for the settings panel's new sections. Full suite: 564 backend (pytest) + 188 frontend (Vitest) passing.

## [1.40.1] — 2026-07-13

### Added — small polish items from the QA pass's "suggested improvements" list
- **PAID stamp on invoice PDF**: a diagonal "Paid" ribbon now overlays the invoice PDF once its status is Paid, so a printed/saved copy is unambiguous at a glance.
- **SLA Compliance empty state**: the Reports → SLA Compliance tab now shows "No resolved tickets for selected period." instead of a bare, unexplained 0% and an all-zero table when there's no data for the selected date range — matching the Technician report's existing empty-state convention.
- **Quote Conversion funnel now shows Rejected/Expired counts**: previously only visible by scrolling to the separate "By Status" table below; now surfaced right alongside the funnel's Approved/Tickets/Invoices summary.
- **"Business billing email" label on the Portal add-user contact picker**: the company's primary contact record (lowest id in the group, which holds the company-level billing email rather than a named person) is now labeled explicitly in the dropdown, instead of looking like just another contact.
- **Clearer visual state while editing a user row** in Settings → Users & Account — a blue inset border accent in addition to the existing background tint, which was easy to miss.

### Tests
- New/updated tests across `test_invoices.py`, `ReportsPage.test.jsx`, `PortalPage.test.jsx`, and `SettingsPage.test.jsx`. Full suite: 551 backend (pytest) + 182 frontend (Vitest) passing.

## [1.40.0] — 2026-07-13

### Added — Customizable Quote/Invoice PDF branding
- New admin-only Settings tab "Quote/Invoice PDFs", following the same pattern as the existing Appearance/Login Page/Client Portal branding settings — company name, website, logo (upload or URL, falls back to a styled text wordmark when unset), primary/accent colors, and a customizable footer line.
- New single-row `document_branding` table (migration 0044) and `GET`/`PUT /api/document-branding` endpoints (any authenticated user can read, admin-only to write).
- Wired into all four previously-hardcoded document templates — the invoice PDF, invoice email, quote PDF, and quote email all had the company name ("ATechSolutions"), colors, and a text-only logo hardcoded and duplicated four times; they now share a `document_branding.py` helper (`get_document_branding()` / `logo_html()`) and render from the saved settings.
- The client-portal-facing invoice PDF endpoint (`portal.py`) was quietly missing the `db` argument `_build_invoice_html` now requires — caught and fixed while wiring this up, before it could have caused a runtime error there.

### Tests
- New `test_document_branding.py` (CRUD + admin-only write + confirms a custom company name/color/footer/logo actually appears in a generated invoice/quote PDF, not just accepted by the settings endpoint) and `DocumentBrandingSettingsPanel.test.jsx`. Full suite: 550 backend (pytest) + 176 frontend (Vitest) passing.

## [1.39.0] — 2026-07-13

### Added — remaining gaps from the full-app QA pass
- **Clients tab: ticket/invoice history and counts.** Expanding a business now shows a summary (ticket count + open count, invoice count + total billed/outstanding) aggregated across every contact in the company, not just the primary record. New `GET /api/clients/company-summary?company=...` endpoint.
- **"Portal Access" link from a client's row/detail.** Both business (company header) and residential clients now have a "Portal Access" button that deep-links straight to the Portal admin page, pre-filtered and auto-expanded to that client — previously portal provisioning was only reachable via the separate sidebar "Portal" section with no path to it from the Clients tab.
- **Notification bell now fires for client-submitted portal tickets and paid invoices.** A ticket submitted via the Client Portal now notifies all active admins (same fallback convention as SLA-breach escalation); an invoice being paid in full (manual or via Stripe webhook) now notifies whoever created it. Previously only appointment scheduling, assignment, and internal comments triggered notifications.
- **Portal "+ New Request" button now uses the configured accent color** instead of a static default blue, matching the rest of the client-portal branding.

### Fixed — naming confusion
- The sidebar's "Recurring" nav item (recurring **tickets**) has been renamed "Recurring Tickets" to avoid confusion with the Invoices page's unrelated "Recurring" tab (a genuine, separate recurring-**invoices** feature) — both previously shared an identical label despite being unrelated features.

### Tests
- New/updated tests across `test_clients.py`, `test_notifications.py`, `ClientsPage.test.jsx`, `PortalApp.test.jsx`, `InvoicesPage.test.jsx`, and a new `PortalPage.test.jsx`. Full suite: 541 backend (pytest) + 171 frontend (Vitest) passing.

## [1.38.3] — 2026-07-12

### Fixed — 10 bugs found by a full-app QA pass
- **Quote "Service" line items rejected on save**: backend `QuoteLineType` enum only defined `labor`/`material` even though the frontend offered "Service" as a full option — added `service = "Service"` (plain string column, no migration needed).
- **`setShowBranding is not defined` console error on every sidebar click**: `src/AppNew.jsx` had two dead calls to a `setShowBranding` that no longer exists anywhere in the file (leftover from a removed branding-preview feature, confirmed via git history) — deleted both.
- **Client Portal showed and allowed payment on Draft invoices**: `backend/app/routers/portal.py`'s invoice list/detail/PDF/checkout routes now exclude Draft-status invoices (404 on direct access), so a client can no longer see or pay an invoice staff hasn't sent yet.
- **Dragging an appointment past the calendar's visible hours created an invisible, unmanageable appointment**: `src/SchedulePage.jsx`'s Day/Week grid only rendered 7am–6pm; an out-of-range appointment had no UI path to find or edit afterward. The grid now spans all 24 hours (scrollable, auto-scrolled to business hours on load), so it's always reachable.
- **Ticket header fields (Status/Priority/Assignee/Type) silently discarded unsaved changes** on navigation, with no warning, unlike Comments/Hours Log which save immediately. `TicketEditor` now shows an immediate "● Unsaved changes…" indicator and warns via `beforeunload` before the 3s autosave debounce completes.
- **Leads CSV export → re-import round-trip lost data / created duplicates**: added the missing `lost_reason`/`id` header aliases and id-based dedup, so re-importing the app's own export now updates existing leads in place instead of duplicating them with most fields blanked.
- **Client "Edit Business" form didn't pre-fill the required Company Name field** when a client's `company` was blank — now falls back to the client's `name`, matching the fallback already used to display it elsewhere.
- **Ticket timer displayed garbled/negative elapsed time** (e.g. `-4:-60:-58`): the backend's naive UTC `started_at` timestamp was being parsed as local time by `new Date(...)`. Added a `parseUtcDatetime()` helper that appends `Z` when no timezone suffix is present, plus a defensive clamp against residual clock skew.
- **Stopping a timer after only a few seconds logged a `$0.00` Hours Log row**: `hours` is a `Numeric(6,2)` column, so anything under ~36 seconds rounded to `0.00`. `stop_timer` now floors any nonzero elapsed time at `0.01` hours instead of rounding down to zero.
- **(Cosmetic) `GET /api/auth/me` 401'd on nearly every full-page navigation**: the access token is intentionally memory-only and always empty right after a page load, so the boot effect's first authed call was guaranteed to 401 before the response interceptor reactively refreshed it. Both app shells now proactively call a new `refreshAccessToken()` on boot before calling any authed endpoint, eliminating the doomed first request.

### Tests
- New/updated tests across `test_quotes.py`, `test_payments.py`, `test_timer.py`, `test_leads_import_export.py`, `SchedulePage.test.jsx`, `TicketEditor.test.jsx`, and `ClientsPage.test.jsx`. Full suite: 537 backend (pytest) + 165 frontend (Vitest) passing.

## [1.38.2] — 2026-07-12

### Fixed — CI was testing stale/incomplete versions
- `.github/workflows/ci.yml` pinned Python 3.12 for backend tests, but the actual backend Dockerfile has run Python 3.13 since the earlier base-image bump (v1.36.1) — CI was silently testing a different Python version than what's deployed. Bumped to 3.13 to match.
- CI never ran the frontend test suite at all — only backend pytest. Added a `test-frontend` job (Node 24, matching the frontend Dockerfile's base image) running `npm ci && npm run test:run`, and made the dev→main auto-push depend on both suites passing instead of just the backend one.

## [1.38.1] — 2026-07-12

### Fixed — Lead CSV import rejected valid values too strictly
- Reported: importing a CSV with `Priority` = `MED` (meant to be Medium) failed to import the row. Root cause: value-alias resolution (`priority`/`source`/`stage`/`outreach_channel`) only matched an exact, pre-listed alias or enum value — anything with trailing punctuation (`"Med."`), a typo, or a variant not already in the alias table hard-failed the row instead of importing.
- `_resolve_enum_alias` now strips trailing punctuation and falls back to fuzzy matching (`difflib.get_close_matches`) against all known alias keys and enum values when an exact match fails, so near-misses like `"Med."` or `"Hgih"` resolve correctly. Genuinely invalid values (e.g. `"urgent"`, not a real priority) still correctly fail — fuzzy fallback only kicks in above a similarity threshold, it doesn't guess wildly.

### Changed — Duplicate-lead detection now also checks contact name/email
- `GET /api/leads/check-duplicates` (used by the New Lead form's live duplicate warning) now additionally accepts and matches `contact_name` (fuzzy, like business name) and `contact_email` (exact, normalized) — previously only business name, website, and phone were checked, so the same person entered under a different company name went undetected.
- Business name matching also gained a fuzzy-similarity fallback (on top of the existing substring check) so minor typos across two entries of the same business are now caught.
- `LeadModal.jsx`'s duplicate-check trigger extended to fire on `contact_name`/`contact_email` changes too, not just business name/website/phone.

### Tests
- `test_leads_import_export.py`: new tests for trailing-punctuation/typo tolerance in priority values, and confirming genuinely invalid values are still rejected.
- `test_leads_duplicates.py`: new tests for business-name fuzzy-typo matching, contact-name fuzzy matching, and contact-email exact/non-matching.

## [1.38.0] — 2026-07-12

### Added — Bare-metal install scripts (no Docker)
- `scripts/linux/install-bare-metal.sh` and `scripts/windows/install-bare-metal.ps1`: fresh-machine installers for machines that don't run Docker at all — everything runs as native OS services instead of containers.
  - **Linux**: detects and supports both `apt` (Debian/Ubuntu) and `dnf` (Fedora/RHEL/Rocky). Installs git/Python/Node/Postgres/nginx via the OS package manager (falls back to NodeSource's setup script if the distro's default Node is too old for Vite), provisions a local Postgres database, sets up the backend in a Python venv running under a dedicated `dispatch` systemd service (`dispatch-backend.service`), builds the frontend, and writes two nginx server blocks (staff app on :80, client portal on `PORTAL_PORT`/:8080) adapted from the existing `nginx.conf`/`nginx.portal.conf`.
  - **Windows**: installs prerequisites via `winget` (Git, Python, Node.js LTS, PostgreSQL), downloads nginx-for-Windows and NSSM directly (neither has a winget package), wraps both the backend and nginx as Windows Services via NSSM so they survive reboots without a login session. Must be run elevated.
  - Both are install-only in this pass (no bare-metal update script yet) and are independent of the existing Docker-based `scripts/*/install.*`/`update.*` — use one deployment model or the other, not both.
  - **Two real bugs caught and fixed via live testing** (Linux script tested end-to-end in a disposable systemd-enabled container — clean install, 3x idempotent re-run, and actual HTTP verification of both the staff app and portal, including the portal's `/api/` allowlist behavior):
    1. An existing Docker-flavored `.env` (no `DATABASE_URL`, just `POSTGRES_DB`/`USER`/`PASSWORD`) was silently accepted as "already configured," leading to a `KeyError: DATABASE_URL` crash at first alembic run. Both scripts now detect this and refuse with a clear message instead of proceeding.
    2. The systemd service setup originally ran `chown -R dispatch:dispatch` over the entire repo (or `backend/` in a later draft), which broke `npm ci` for the invoking user in the next step, and broke re-running the script at all (the backend venv/migrations, run as the invoking user, lost read access to their own files on a second pass). Fixed by keeping `backend/` owned by the invoking user with group-read access for the `dispatch` service user, and scoping actual ownership transfer to just the upload directory.

## [1.37.0] — 2026-07-12

### Added — Install scripts (`scripts/linux/`, `scripts/windows/`)
- `scripts/linux/install.sh` and `scripts/windows/install.ps1`: fresh-machine installers. Check for git/Docker (Compose v2) prerequisites without installing them, clone the repo (or reuse the current checkout if already run from inside one), generate a real `.env` with a random `SECRET_KEY`/`POSTGRES_PASSWORD` (never the placeholder values from `.env.example`/`.env.demo`, and never overwritten if `.env` already exists), then `docker compose up -d --build`. The Windows version works on both Windows PowerShell 5.1 and PowerShell 7 (uses `RNGCryptoServiceProvider` for the random secrets rather than the .NET-6-only `RandomNumberGenerator.Fill`).
- `scripts/linux/update.sh` and `scripts/windows/update.ps1`: independent copies of `upgrade.sh`'s pull/rebuild/restart logic, kept separate by design rather than sharing code with `upgrade.sh` (which stays at the repo root, untouched). Kept alongside the install scripts for discoverability.
- Added the previously-missing `.env.demo` (referenced by the README's manual "Run" instructions and carved out of `.gitignore`, but never actually committed) — fixed placeholder secrets, explicitly labeled as local-eval-only.
- Verified end-to-end on a disposable test checkout (not a clone from GitHub, to avoid touching the real remote): `install.sh` correctly detects an existing checkout and skips cloning, generates `.env` with real random secrets, boots a healthy stack, and is idempotent (a second run leaves an already-generated `.env` untouched); `update.sh` correctly pulls a simulated upstream change, rebuilds, and restarts with the Postgres data volume preserved throughout.

## [1.36.3] — 2026-07-12

### Docs — Clarified how/when to run `upgrade-postgres.sh`
- Answers the "do I run this before or after `upgrade.sh`?" question directly: `upgrade-postgres.sh` is a separate, standalone script that is never called by `upgrade.sh` and doesn't change with app releases. Run it on its own, verify the app works against the new Postgres version, then resume normal `upgrade.sh` app-code updates afterward — don't do both in the same sitting, so a problem is easy to attribute to one change or the other.
- Added a step-by-step runbook and a pre-flight requirements list (run from the repo root, stack already up with `postgres` healthy, take an independent backup first, ensure disk space for both the dump and a full copy of the old volume) to the script's header comment and to the README's Postgres-upgrade section.

## [1.36.2] — 2026-07-12

### Added — `upgrade-postgres.sh`
- New script for the Postgres major-version upgrade intentionally deferred in 1.36.1: dumps the running database (`pg_dump -F custom`), stops the stack, renames (never deletes) the old data volume as a safety net, starts a fresh container on the target version, restores the dump, then brings the rest of the stack back up. Prints an explicit rollback procedure at the end.
- Handles a Postgres-image-level breaking change discovered while building/testing this script: **Postgres 18 changed the official Docker image's expected data layout** — it now wants a single volume mount at `/var/lib/postgresql` (data lives in a version-numbered subdirectory underneath), not a mount directly at `/var/lib/postgresql/data` like every version through 17. Mounting the old way makes an 18+ container refuse to start at all. The script detects a target major version ≥ 18 and rewrites `docker-compose.yml`'s volume line accordingly; targets below 18 are unaffected.
- Verified end-to-end against a disposable test stack (16 → 18, with canary rows inserted beforehand): confirmed the data survives the dump/restore, the app's own `alembic upgrade head` runs cleanly against the new instance and comes up healthy, and the printed rollback procedure genuinely restores both the original image tag and the original volume mount path with no data loss.
- Fixed a bug caught during that same testing: the image-tag replacement in `docker-compose.yml` used `\s` in a `sed -E` pattern, which BSD/macOS `sed` doesn't support as whitespace — the substitution silently no-opped and the compose file was left unchanged. Replaced with `[[:space:]]`, which works on both BSD and GNU `sed`, and added a hard post-edit verification step (the script now aborts loudly if the rewritten file doesn't actually contain the target image, instead of silently continuing against the old version).

## [1.36.1] — 2026-07-12

### Changed — Bumped Docker base images
- `node:20-alpine` → `node:24-alpine` (frontend build stage only — never ships in the running containers, which serve via nginx)
- `python:3.12-slim` → `python:3.13-slim` (backend runtime)
- `nginx:1.27-alpine` → `nginx:1.29-alpine` (both frontend/portal serving stages)
- **Postgres intentionally left at `postgres:16-alpine`** — a major-version bump doesn't upgrade the on-disk data format in place and would require a `pg_dump`/`pg_restore` across the version boundary against the live `postgres_data` volume. Revisit separately with a deliberate migration procedure rather than as part of a routine image bump.
- Verified via a from-scratch `docker compose build --no-cache`: full backend test suite (523) green under Python 3.13, full frontend test suite (160) green under Node 24, and a live `docker compose up` smoke test (setup wizard, backend health check, portal reachability) all passing.

## [1.36.0] — 2026-07-12

### Added — Leads (sales pipeline)
- New "Leads" nav item and page (`/leads`, `FEATURE_LEADS`-gated) for tracking sales prospects before they become a Client: pipeline stages (New → Contacted → Qualified → Proposal → Won/Lost), priority, source, outreach channel, contact/business info, notes, and a value estimate. New `leads`/`lead_activities` tables (migration 0043).
- **Duplicate detection** — while creating a lead, a debounced check against business name, website, and phone (fuzzy name match, exact site/phone match, checked against all leads including Lost) warns before you re-add a prospect that's already being tracked.
- **Bulk actions** — select multiple leads to bulk-update priority/outreach channel/dates or bulk-delete. Bulk-moving to Lost is disallowed since a lost reason has to be entered per lead.
- **CSV import/export** — bulk-import leads from a spreadsheet with forgiving header matching ("Company Name", "Status", etc.), common shorthand for priority/source/stage values, and tolerant encoding (handles Excel/Windows exports); a sample CSV is downloadable and round-trips cleanly. Export produces a full CSV snapshot of all leads.
- **Activity timeline** — each lead has a log of calls/emails/notes/meetings plus system-generated stage-change entries, shown alongside the edit form.
- **Convert to Client** — a Won lead can be converted with one click into a real Dispatch Client (business name, contact email/phone, address, and notes carried over), following the same conversion pattern already used for Quote → Invoice. The lead keeps a reference to the Client it became.

### Tests
- `test_leads.py`, `test_leads_duplicates.py`, `test_leads_bulk.py`, `test_leads_import_export.py` — CRUD, stage transitions, duplicate matching, bulk update/delete, CSV import/export, and lead→Client conversion.
- `LeadsPage.test.jsx`, `LeadModal.test.jsx` — tab filtering, bulk selection/delete, duplicate warning, Lost-reason requirement, Convert to Client, activity timeline.

## [1.35.1] — 2026-07-11

### Fixed — Client Portal branding not applying in production
- `nginx.portal.conf` (the Client Portal's nginx config, used in Docker deployments) only allowlisted `/api/portal/*` — the new `/api/portal-branding/public` endpoint added in 1.35.0 didn't match that prefix and was silently blocked by the catch-all `location /api/ { return 404; }` rule. The portal login screen's fetch failed and fell back to hardcoded defaults, so custom company name, colors, logo, and font colors never appeared on the deployed portal even though they saved correctly in Settings.
- Added an explicit allowlist entry for `/api/portal-branding/public` in `nginx.portal.conf`. Confirmed via a full `docker compose up --build` run that the portal login page now reflects saved branding (company name, primary/accent color, and all three font colors).
- Not caught earlier because local dev (`npm run dev`, Vite) has no nginx layer in front of the API, so this class of bug only surfaces in a Docker/production-style deployment.

## [1.35.0] — 2026-07-10

### Added — Font colors, everywhere
- All three branding settings (Appearance, Login Page, Client Portal) gained a new **Font Colors** section: Body Text, Muted Text, and Text on Buttons/Headers — three new fields (`text_color`, `muted_color`, `on_color_text`) on each of the `branding`, `login_branding`, and `portal_branding` tables (migration `0042`).
- These now apply app-wide, not just to the settings panels themselves: the 15 staff-app pages (Dashboard, Tickets, Quotes, Invoices, Settings, etc.) that each hardcoded their own text colors now read from shared CSS custom properties (`--dispatch-text`, `--dispatch-muted`, `--dispatch-on-color`) set by the Appearance settings — one change point instead of 15 independent hardcoded palettes. The Login Page and Client Portal do the same via their own respective settings.
- Primary/accent-colored buttons and headers across the app (and the Client Portal's header) now use the "Text on Buttons/Headers" color instead of assuming white — so a light primary color no longer forces illegible white-on-white buttons.
- PDF/print output (ticket exports, form exports) is unaffected — those render in a separate print window outside the app's styling and were intentionally left out of scope.

### Changed — Microsoft-style login redesign
- Both the staff Login page and the Client Portal login screen were redesigned with a cleaner, Microsoft/Office-365-style look: a plain background with a simple centered card (the staff login's colored top nav bar is gone), and matching Segoe UI typography on both surfaces (the portal previously used a different font).
- **Email-first sign-in flow** on both pages: you now enter your email and continue, then enter your password on a second screen (with a "Use another account" link back to the email step) — matching how Microsoft's own sign-in works, instead of one combined email+password form. The existing 2FA step (staff only) now follows as a third step, unchanged in how it works.
- No backend/API changes — `login`/`portalLogin` already accepted email and password together; only when each field is shown in the UI changed.

### Tests
- Extended `test_branding.py`, `test_login_branding.py`, `test_portal_branding.py`: new font-color fields default correctly and persist through updates.
- Rewrote `src/__tests__/LoginPage.test.jsx` (11 tests) for the new email-first flow.
- Extended `src/__tests__/PortalBranding.test.jsx` (+1) for the portal's email-first flow.
- Extended `BrandingSettingsPanel.test.jsx`, `LoginPageSettingsPanel.test.jsx`, `PortalSettingsPanel.test.jsx` (+1 each): Font Colors section renders and saves.

## [1.34.0] — 2026-07-10

### Added — Customizable Login Page and Client Portal branding
- Two new admin-only Settings tabs — **Login Page** and **Client Portal** — let you customize the look of two surfaces that were previously fully hardcoded to "ATechSolutions" and fixed colors: the staff sign-in screen and the entire Client Portal (portal login, forced-password-change screen, and the authenticated portal header). Each is a **separate, independent setting** from the other and from the existing staff-app Appearance settings — changing one never affects the others.
- Both surfaces render before any login exists, so their settings are readable via new public (no-auth) endpoints — `GET /login-branding/public` and `GET /portal-branding/public` — returning only cosmetic display fields (company name, colors, logo). Admin editing uses separate authenticated `GET`/`PUT /login-branding` and `GET`/`PUT /portal-branding` endpoints, same admin-only pattern as the existing Appearance settings.
- New `login_branding` and `portal_branding` tables (single row each, migration `0041`), following the same singleton pattern as the existing `branding` table.
- Internal: extracted the shared logo-upload UI (`fileToDataUrl`, `UploadButton`, color presets) out of `BrandingSettingsPanel.jsx` into `src/brandingUpload.jsx` so all three appearance panels reuse the same upload/preset code instead of duplicating it.

### Tests
- New `backend/tests/test_login_branding.py` and `test_portal_branding.py` (+14 total): public endpoint requires no auth and returns defaults on a fresh install, admin-only update, technician rejected, updates persist and are independent of each other and of the staff `branding` table.
- New `src/__tests__/LoginPageSettingsPanel.test.jsx` (+4), `src/__tests__/PortalSettingsPanel.test.jsx` (+3), `src/__tests__/PortalBranding.test.jsx` (+1): save/close/error-toast behavior for both new settings panels, and the portal login screen rendering fetched branding instead of the hardcoded default.
- Extended `src/__tests__/LoginPage.test.jsx` (+2): renders fetched company name/subtitle, falls back to defaults if the fetch fails.

## [1.33.0] — 2026-07-10

### Changed — Services are now selected the same way as Materials
- The ticket editor's Services section previously used a plain dropdown listing the entire ~30/10-item service catalogue with no search. It now uses the same type-to-search input + filtered dropdown that Materials already use — type a few letters, see matching services with a preview price, click to autofill. Selection behavior (flat/per-unit/hourly pricing fields) is unchanged, only the picker UI.
- **Quotes gained a third line type, "Service"** (alongside the existing Labor/Material), searchable against the same service catalogue the ticket editor uses, filtered by the quote's client type (business/residential) — falls back to business if no client is picked yet. Picking a service autofills the line's description and a starting price (flat-fee services use their base price; per-unit and hourly services use their rate) into the line's existing qty/unit_price/amount fields — freely editable afterward, same as Material lines. No schema/database change — quote lines still only carry qty × unit_price = amount.
- Internal: extracted the `SERVICES` catalogue out of `App.jsx` into its own `src/services.js` module so both `App.jsx` and `QuotesPage.jsx` can import it without a circular dependency.

### Tests
- Extended `src/__tests__/TicketEditor.test.jsx` (+3): the Services section renders a search input instead of a dropdown, typing filters matches and picking one autofills the row, and a non-matching search shows "No matches".
- Extended `src/__tests__/QuotesPage.test.jsx` (+3): switching a line to "Service" shows the search input, typing shows matching catalogue entries, and picking a flat-fee service autofills qty/unit_price/amount.

## [1.32.0] — 2026-07-09

### Changed — Branding/Appearance now saved server-side
- The Appearance settings panel (New UI → Settings → ✦ Appearance) previously saved company name, tagline, logo, favicon, colors, and sidebar style **only in that browser's `localStorage`** — the panel literally said so. That meant the look didn't survive a cache clear, wasn't shared across devices, and different users/browsers could see different branding for what's supposed to be one company identity.
- Branding is now a single company-wide row in the database, fetched on load and shown to every logged-in user the same way. New `GET /branding` (any authenticated user) / `PUT /branding` (admin-only) endpoints; new `branding` table (migration `0040`).
- **The Appearance tab is now admin-only** — previously any logged-in user could open and change it; non-admins now only see "Users & Account" under Settings.
- Uploaded logos/favicons are still stored as data URLs (same upload mechanism as before), just persisted in the new `branding` table instead of `localStorage`.
- Live preview while editing is unchanged (colors/logo update instantly as you type/pick), only what happens on **Save** changed — it now calls the API instead of writing to `localStorage`, and shows an error toast if the save fails instead of silently succeeding.

### Tests
- New `backend/tests/test_branding.py` (+5): default values on a fresh install, admin update + persistence across reads, technician update rejected (403), repeated updates don't clobber unrelated fields.
- New `src/__tests__/BrandingSettingsPanel.test.jsx` (+3): save calls the API and shows the confirmation, a failed save shows an error toast instead of a false "Saved", cancel reverts the live preview without calling the API.

## [1.31.0] — 2026-07-09

### Added — Projects, a top-level entity wrapping Quote → Ticket → Invoice
- New **Projects** nav item and `/projects` page, gated by `FEATURE_QUOTES` — until now the only way to see "the things I'm running as projects" was the Quotes list, which also includes every quote created without a project name. A Project is a distinct entity.
- **+ New Project** now prompts for a project name first (small modal), then creates the Project and a linked Draft Quote in one step and takes you straight into the quote editor to fill in the client and line items — replacing the previous behavior of just opening a blank `/quotes/new` form. The Dashboard funnel's "+ New Project" button now opens this same page instead.
- The Projects list shows one row per project with its Quote status, Ticket status (once the quote is approved — the existing auto-create-ticket-on-approval flow is unchanged), and Invoice status (once that ticket is converted — the existing flow is also unchanged), each linking straight through to the underlying record. A derived **Stage** badge (Quote / Ticket / Invoice) shows how far along the project is.
- New `projects` table and `quotes.project_id` column (migration `0039`). `Quote.project_name` (the existing free-text label used on the quote/PDF/email) is unchanged and still works exactly as before for quotes created outside this flow — Project is an additional, optional wrapper, not a replacement.
- New endpoints: `POST /projects` (creates project + draft quote), `GET /projects` (list with derived status), `GET /projects/{id}`.

### Tests
- New `backend/tests/test_projects.py` (+9): project creation links a draft quote, stage derivation at each point in the lifecycle (quote-only, ticket-created, invoice-converted), 404/503/validation handling, and confirms quotes created without a project are unaffected.
- New `src/__tests__/ProjectsPage.test.jsx` (+4): list rendering with derived statuses, empty state, the new-project modal's create-and-navigate flow, and its failure-toast path.
- Updated `src/__tests__/DashboardPage.test.jsx`'s existing "+ New Project" test to assert navigation to `/projects` instead of `/quotes/new`.

## [1.30.0] — 2026-07-09

### Added — Material categories, bulk edit, and a ticket Materials Used section
- Materials now have an optional **category** (free text, with autocomplete suggestions drawn from existing categories). The catalog (Settings → Materials) is sorted and grouped by category, then name, then unit price, with a bold subheader row per category (including an "Uncategorized" group). Category is searchable in the catalog's search box but intentionally **not shown** in the compact search-and-autofill dropdown used when adding a Material line to a quote — that dropdown stays name/price only.
- **Bulk edit** on the Materials catalog: select any number of rows via checkboxes (or "select all") to Set Category, Adjust Price (`+X%`, `+/-$X`, or set to a flat `$X`, clamped at 0), or Delete — all in one action. New admin-only endpoints `POST /materials/bulk/category`, `/bulk/delete`, `/bulk/price`; unknown ids in a bulk request are silently ignored rather than erroring.
- New `GET /materials/categories` endpoint returning distinct category names in use, powering the autocomplete.
- CSV import/export both gained the `category` column (optional on import, defaults to blank; validated to 120 characters with a per-row error like other fields).
- New **Materials Used** section on tickets, directly under Hours Log: search the catalog or type a new name, set quantity, get an editable autofilled unit price and a running subtotal — mirrors Hours Log's shape exactly. Billing/reference only (no inventory/stock tracking). Rolls into the ticket's grand total, the Invoice Summary panel, the printed/PDF ticket, the ticket CSV export (new "Materials Total" column), the Dashboard's ticket-total aggregation, and both ticket→invoice conversion paths (one invoice line per material, same as service lines and hour logs).
- New `ticket_materials` table (migration `0038`) snapshots `name`/`unit_price` at time of use — like `ServiceLine` already does for the service catalogue — so later catalog edits or deletions never change a ticket's historical cost. New `materials` column: migration `0037` adds `category`.

### Tests
- New tests in `backend/tests/test_materials.py` (+19): category create/update, CSV import with category (including a too-long-category row error), category-aware sort order, `GET /materials/categories`, and each bulk endpoint's success path, unknown-id handling, empty-result 400, admin gating, and feature-toggle gating.
- New tests in `backend/tests/test_tickets.py` (+3): creating/updating a ticket with `materials_used`, and the CSV export's new Materials Total column.
- New test in `backend/tests/test_invoices.py` (+1): attaching a ticket with materials used to an invoice produces one invoice line per material.
- New tests in `src/__tests__/SettingsPage.test.jsx` (+5): category column/grouping render, category search filtering, saving a category on the add/edit form, and each bulk action (set category, delete, adjust price).
- New tests in `src/__tests__/TicketEditor.test.jsx` (+5): Materials Used section rendering, catalog-match autofill, row removal, hiding when the feature is disabled, and materials rolling into the Invoice Summary total.
- New tests in `src/__tests__/helpers.test.js` (+4): `calcMaterialsTotal`.

## [1.29.0] — 2026-07-09

### Added — CSV import for Materials
- New **Import CSV** button on Settings → Materials (admin only): upload a CSV with `name` (required), `description`, `unit_price` columns to bulk-create catalog entries. Previously the only way to add materials was one at a time via the "+ New Material" form.
- Validates every row before writing anything — a single malformed file can't half-import. Per-row errors (missing name, name/description too long, unrecognized `unit_price`, negative `unit_price`) are collected and returned alongside a count of successfully created rows, so valid rows still get created even when some rows fail; the row number in each error matches what the user sees in a spreadsheet (header = row 1).
- `unit_price` tolerates common spreadsheet formatting — a leading `$` and thousands-separator commas (e.g. `"$1,234.56"`) are accepted.
- Limits: 2 MB file size, 5000 rows, UTF-8 (BOM tolerated) encoded CSV with a header row.
- New `POST /materials/import` endpoint (admin-only, gated by the existing `FEATURE_MATERIALS` toggle); new `importMaterialsCsv()` in `src/api/materials.js` using the same `FormData` upload pattern as document uploads.

### Tests
- New tests in `backend/tests/test_materials.py` (+8): successful import, missing required column, default description/price when omitted, per-row error reporting without blocking valid rows, `$`/comma price parsing, empty file rejection, admin gating, feature-toggle gating.
- Extended `src/__tests__/SettingsPage.test.jsx` (+3): file selection triggers the upload and refreshes the list, partial-failure error summary renders per row, request failure shows a toast.

## [1.28.0] — 2026-07-09

### Fixed — invoice PDF/email XSS gap, Dashboard funnel layout
- Closed the invoice-side counterpart of the XSS gap fixed for quotes in 1.27.0: `_build_invoice_html` and `_send_invoice_email` (`backend/app/routers/invoices.py`) were interpolating `client_name`, `client_email`, `client_address`, `notes`, line-item descriptions, payment method/note, and the send-invoice recipient/message into HTML unescaped. All are now HTML-escaped via `html.escape()`.
- Fixed the Dashboard's Quote → Ticket → Invoice funnel widget: each stage was rendered inside its own equal-width flex item with a percentage-width bar computed against that item's own width rather than the row's, so all three stages rendered at roughly the same size regardless of actual counts, with uneven gaps between them. Replaced with a 3-column grid where each cell shows a genuinely proportional bar, the count, an "of N" context hint for stages 2/3, and the label — no more mismatched spacing.

### Added — "+ New Project" button
- The Dashboard's Quote → Ticket → Invoice funnel card now has a **+ New Project** button that opens the quote creation form (`/quotes/new`) — a clear, direct entry point into the workflow the funnel visualizes.

### Tests
- Extended `backend/tests/test_invoices.py` (+3 tests): invoice PDF escaping (client fields, line-item descriptions, notes), payment method/note escaping, and send-invoice email escaping — mirroring the quote-side regression tests from 1.27.0.
- Extended `src/__tests__/DashboardPage.test.jsx` (+1 test, and wrapped existing tests in `MemoryRouter` since the widget now navigates): clicking + New Project routes to `/quotes/new`.

## [1.27.0] — 2026-07-09

### Added — project name on quotes
- Quotes now have an optional **Project Name** field (e.g. "Office Network Upgrade"), shown in the quote form, the quote list, the PDF, and the send-by-email view.
- When an approved quote's auto-created ticket is generated, its title uses the project name (`"{Project Name} — Quote {id} approved"`) instead of the generic fallback, when a project name is set.
- New `quotes.project_name` column (migration `0036`), nullable-free with an empty-string default so existing quotes are unaffected.
- Fixed a pre-existing XSS gap while touching the quote PDF/email templates: `client_name`, `client_email`, line-item descriptions, notes, and the send-quote recipient/message were being interpolated into the HTML unescaped. All are now HTML-escaped, matching the security-standards requirement already enforced elsewhere (e.g. `printTicket()`). The equivalent gap in the invoice PDF/email templates was fixed in 1.28.0.

### Tests
- Extended `backend/tests/test_quotes.py` (+4 tests): project name round-trips through create/list, appears in the PDF, is HTML-escaped (regression test for the fix above, using `<script>`/`<b>` payloads in `client_name`/`project_name`), and flows into the auto-created ticket's title.
- Extended `src/__tests__/QuotesPage.test.jsx` (+1 test): project name renders in the list and populates the edit form.

## [1.26.0] — 2026-07-09

### Added — backup & restore to NAS
- Database + uploads are now backed up to a NAS share over SMB2/3, pushed directly from the backend container using the `smbprotocol` library — no CIFS mount, no elevated container privileges. Configured entirely via new `BACKUP_NAS_*` env vars.
- Runs on a configurable schedule (`BACKUP_INTERVAL_HOURS`, default 24h) plus a manual **Backup Now** button in a new Settings → Backup tab (admin only). Old backups are pruned automatically beyond `BACKUP_RETENTION_COUNT` (default 14).
- Each backup archive contains a `pg_dump -Fc` database dump, a full copy of the uploads directory, and a manifest (timestamp, app version, sizes).
- **Restore from Backup**: admin-only, requires re-entering your password (mirrors the 2FA-disable confirmation flow), shows the exact backup's timestamp/size before the destructive confirm, then restores the database (`pg_restore --clean --if-exists`) and replaces the uploads directory before the backend process exits and restarts under Docker's `restart: unless-stopped`. The app is briefly unavailable during this — by design, since no request can safely keep being served through a mid-flight database replacement.
- `upgrade.sh` now runs a best-effort backup automatically before every upgrade.
- New `backup_runs` table (migration `0035`) tracks backup history (status, size, filename, triggered-by) so the Settings tab can show recent activity without querying the NAS on every page load.
- New `FEATURE_BACKUPS` toggle (default enabled); the feature also requires `BACKUP_NAS_HOST`/`BACKUP_NAS_SHARE` to be set to actually run — otherwise the scheduled loop silently skips every cycle and "Backup Now" fails with a clear error, rather than crash-looping on an unconfigured install.

### Tests
- New `backend/tests/test_backups.py` (19 tests): router endpoints (history, manual trigger, NAS listing, restore password verification, admin gating, feature toggle), and the `backup` module's own logic (archive building, retention, NAS username/DATABASE_URL parsing, failure handling) — all mocking `subprocess` (pg_dump/pg_restore) and `smbclient` (the network) rather than requiring a real Postgres/NAS.
- Extended `src/__tests__/SettingsPage.test.jsx` (+7 tests) covering the Backup tab's visibility by role/feature flag, backup history rendering, the Backup Now action, listing NAS backups, and the restore confirmation's password requirement.

## [1.25.0] — 2026-07-08

### Added — Quote → Ticket → Invoice workflow
- Approving a quote now automatically creates and links a Ticket, seeded with the quote's line items as hour-log entries (one entry per line, `hours=1` and `rate=line amount` so the ticket's computed total matches the quote's total exactly without inflating the Technician Report's logged-hours stat). No manual step required.
- When a ticket linked to an Approved, not-yet-converted quote is marked Resolved or Closed, the ticket editor prompts to convert the originating quote into an invoice — reuses the existing Convert to Invoice action, and defers the save until the prompt is resolved (converted or dismissed) so the modal isn't skipped by navigation.
- Ticket auto-creation is tolerant of failure: if it errors for any reason, the quote's approval still succeeds — the derived ticket is a side effect, not a precondition.
- New Dashboard funnel widget: **Quotes Approved → Tickets Created → Invoices Converted** stage counts.
- New admin-only Reports tab: **Quote Conversion** — counts per quote status, approval-to-ticket and ticket-to-invoice timing, conversion rates, and $ value per stage, with CSV export.
- No schema changes required (migration `0034` is a no-op, kept only to preserve sequential numbering) — the workflow runs entirely on the existing `Quote.ticket_id`/`converted_invoice_id` columns plus a new `ticket_id` filter on `GET /quotes`. Bundled under the existing `FEATURE_QUOTES` toggle — no new toggle introduced.

### Tests
- New `backend/tests/test_quote_ticket_workflow.py` (8 tests): auto-creation on approval, hour-log seeding and value-preservation, zero-line quotes, the `ticket_id` filter, tolerant failure handling, the `FEATURE_QUOTES` gate, and dashboard funnel counts.
- Extended `backend/tests/test_reports.py` (+7 tests): the new quote-conversion report and its CSV export, admin gating, date filtering.
- New `src/__tests__/TicketEditor.test.jsx` (5 tests), `src/__tests__/DashboardPage.test.jsx` (3 tests — first dedicated Dashboard frontend tests); extended `src/__tests__/ReportsPage.test.jsx` (+2 tests).

## [1.24.0] — 2026-07-08

### Added — materials catalog for quotes
- Quote line items can now be tagged **Labor** or **Material**. Material lines get a searchable autocomplete (typing filters a reusable parts catalog) that autofills the description and unit price, and rounds quantity up to the nearest whole unit on pick or on switching a line's type to Material.
- New admin-managed **Materials** tab in Settings (Settings → Materials): create/edit/delete catalog entries (name, optional description, default unit price), with a search box to filter the list.
- New `Material` model/table and `quote_lines.item_type` column (migration `0033`). New `FEATURE_MATERIALS` toggle (default enabled) — disabling it 503s the materials API and hides the Settings tab; existing quote lines keep whatever type they were saved with.

### Tests
- New `backend/tests/test_materials.py` (9 tests): admin-only create/update/delete, technician read access, 404 on unknown id, and the `FEATURE_MATERIALS` toggle.
- Extended `backend/tests/test_quotes.py` (+1 test) covering a quote created with a Material-type line.
- Extended `src/__tests__/SettingsPage.test.jsx` (+3 tests) covering the Materials tab's visibility by role and feature flag.

## [1.23.0] — 2026-07-06

### Added — two-factor authentication (2FA)
- Staff can enable TOTP-based two-factor auth from Settings → **Security**: scan a QR code with an authenticator app (Google Authenticator, Authy, 1Password, etc.), confirm with a 6-digit code, and receive 10 one-time backup codes to store somewhere safe (shown once, never again).
- Login becomes a two-step flow for accounts with 2FA enabled: `POST /auth/login` with email+password returns a short-lived `login_token` instead of real tokens when 2FA is required; `POST /auth/login/2fa` exchanges that token plus a TOTP or backup code for the actual access/refresh tokens. Accounts without 2FA enabled see no change — `/auth/login` still returns tokens directly in the same call.
- Backup codes are one-time use: each is removed from the account the moment it's used to log in, so a leaked/used code can't be replayed.
- Disabling 2FA requires re-entering your password (`POST /auth/2fa/disable`), preventing a hijacked access token alone from turning off the second factor.
- **Unlike every other feature toggle in this app, `FEATURE_2FA` defaults to `false`** — it changes the login flow itself, so it must be an explicit opt-in per deployment rather than something that silently changes behavior for every existing installation on upgrade. Flipping it off later never locks anyone out: login skips straight to issuing tokens regardless of whether a user previously enrolled.
- New `pyotp`, `qrcode`, and `pillow` backend dependencies (QR code generation only — no other imaging use). New `User` columns `totp_secret`, `totp_enabled`, `backup_codes` (migration `0032`).

### Tests
- New `backend/tests/test_2fa.py` (16 tests): setup/enable/disable, wrong-code rejection, the full two-step login flow, backup-code login and one-time consumption, pending-login tokens being rejected as access tokens, and the `FEATURE_2FA` toggle (including that flipping it off never blocks a previously-enrolled user's login).
- New `src/__tests__/LoginPage.test.jsx` (6 tests) and extended `SettingsPage.test.jsx` (+6 tests) covering the Security tab's full enroll/disable UI flow.

## [1.22.0] — 2026-07-05

### Added — per-client SLA tiers
- Business clients can now be assigned an optional **SLA Tier** (Gold/Silver/Bronze) from the Edit Business form on the Clients page. Gold halves the global per-priority SLA hours (faster deadlines), Bronze extends them 1.5x (more relaxed), and Silver is a passthrough alias — no tier set behaves exactly as before (uses the global table).
- The tier is looked up and applied wherever SLA deadlines are computed: manual ticket creation/editing (`routers/tickets.py`) and the recurring-ticket background loop (`tasks.py`) — one shared `_sla_deadlines(priority, from_dt, tier)` helper, not a second implementation.
- Changing a ticket's client (not just its priority) now also triggers an SLA deadline recompute, so moving a ticket onto a tiered client's account picks up that tier's deadlines.
- New `Client.sla_tier` column (migration `0031`), validated against `gold`/`silver`/`bronze` — an invalid value is rejected with 422, and the field is silently ignored (stored as null) when `FEATURE_SLA_TIERS` is off, so a toggle flip never leaves a tier value with no effect.
- Gated behind `FEATURE_SLA_TIERS` (default enabled) — disabling it hides the SLA Tier field/select from the Clients UI and every ticket falls back to the global table regardless of what's stored.

### Tests
- New `backend/tests/test_sla_tiers.py` (9 tests): tier CRUD on clients, invalid-tier rejection, gold tightens / bronze loosens / silver matches the global Urgent SLA deadline, and the toggle disabling tier effects and nulling the field on write.
- New `src/__tests__/ClientsPage.test.jsx` (3 tests): tier display when enabled, hidden when disabled, and the edit form's SLA Tier select saving the chosen value.

## [1.21.0] — 2026-07-05

### Added — SLA-breach escalation
- New background check (every 5 minutes) scans for tickets that have breached their SLA response or resolution deadline and fires an in-app notification — to the assignee if the ticket is assigned, or to every active admin if it isn't. Reuses the existing SLA deadline computation (`_sla_deadlines`/`SLA_HOURS` in `routers/tickets.py`) rather than a second implementation.
- A breach only notifies once: `Ticket.sla_breach_notified_at` guards against re-notifying every cycle for a ticket that's still breached. It's cleared whenever the ticket's deadlines are legitimately recomputed — resuming from Awaiting Client/On Hold, a priority change, or reopening from Resolved/Closed — so a ticket can be re-notified if it breaches again later.
- Paused tickets (`sla_paused_at` set) and tickets already Resolved/Closed are never flagged.
- Gated behind `FEATURE_SLA_ESCALATION` (default enabled) — disabling it stops the background loop from starting at all. This toggle only controls the loop (there's no request endpoint of its own to 503).
- New column `tickets.sla_breach_notified_at` (migration `0030`).

### Tests
- New `backend/tests/test_sla_escalation.py` (6 tests): notifies assignee, notifies all admins when unassigned, only notifies once per breach, paused tickets are skipped, resolved tickets are skipped, and reopening a ticket clears the notified guard so it can be flagged again.

## [1.20.0] — 2026-07-05

### Added — canned responses / macros
- Admins can now manage a library of reusable comment snippets from Settings → **Canned Responses** (create/edit/delete). Any authenticated staff member can read the library and insert a snippet into the comment box on a ticket — inserting appends the snippet's text to whatever's already typed, rather than replacing it.
- New table `canned_responses` (migration `0029`), new `/api/canned-responses` CRUD endpoints — list is any authenticated user, create/update/delete are admin-only (a deliberate stricter rule than the existing `TicketTemplate` CRUD, which any staff member can manage).
- Gated behind `FEATURE_CANNED_RESPONSES` (default enabled) — disabling it 503s the endpoints and hides both the Settings tab and the comment-box picker.

### Tests
- New `backend/tests/test_canned_responses.py` (9 tests): admin-only create/update/delete enforcement, any-staff read, 404, and the `FEATURE_CANNED_RESPONSES` 503 toggle.
- Extended `src/__tests__/SettingsPage.test.jsx`: Canned Responses tab visibility for admin vs. technician, and for the feature flag on/off.

## [1.19.0] — 2026-07-05

### Added — global search
- New search box in the staff topbar: type to search tickets, clients, invoices, and quotes at once, debounced 300ms, with a grouped results dropdown (click a row to jump straight to that record).
- New `GET /api/search?q=` endpoint aggregates all four entities in one call, capped at 10 results per entity (tickets/clients matched on name/company/email/title/ID; invoices/quotes matched on client name/ID). This is a quick-search dropdown, not a full results page — no pagination.
- Gated behind `FEATURE_GLOBAL_SEARCH` (default enabled) — disabling it 503s `/api/search` and removes the topbar search box.

### Tests
- New `backend/tests/test_search.py` (8 tests): each entity's matching, empty-results shape, missing-query 422, the `FEATURE_GLOBAL_SEARCH` toggle, and quotes being omitted from results when `FEATURE_QUOTES` is separately disabled.
- New `src/__tests__/GlobalSearch.test.jsx`: debounced search-and-render, click-to-navigate-and-clear, no dropdown on empty query.

## [1.18.0] — 2026-07-05

### Added — quotes/estimates
- New **Quotes** page (staff nav): send a quote with the same line-item/tax/PDF/email shape as invoices, gated behind a status flow — `Draft → Sent → Approved/Rejected/Expired`. Only Draft quotes can be edited; every other state is locked so what the client actually saw is preserved.
- **Convert to Invoice**: an Approved quote gets a one-click "Convert to Invoice" action that copies the client, line items, tax rate, and totals into a new Draft invoice. A quote can only be converted once (`converted_invoice_id` tracks it); the resulting invoice's creation is logged to its own audit trail (quotes don't have a separate audit trail of their own).
- New `FEATURE_QUOTES` env var (default enabled) — disabling it 503s all `/api/quotes*` endpoints and hides the Quotes nav item, following the same toggle pattern introduced in v1.17.0. This release also adds four more toggles for the rest of Phase 14 ahead of their features shipping: `FEATURE_GLOBAL_SEARCH`, `FEATURE_CANNED_RESPONSES`, `FEATURE_SLA_ESCALATION`, `FEATURE_SLA_TIERS` (all present in `/api/config` now; their corresponding features land in follow-up releases).
- New tables `quotes`/`quote_lines` (migration `0028`), new `/api/quotes` CRUD + `/status` transition + `/convert` + `/send` + `/pdf` endpoints.

### Tests
- New `backend/tests/test_quotes.py` (16 tests): CRUD, status-transition validation (valid and invalid transitions, terminal states), convert-to-invoice (success, wrong status, already-converted), PDF, send-marks-Sent, and the `FEATURE_QUOTES` 503 toggle.
- New `src/__tests__/QuotesPage.test.jsx`: list rendering, new-quote form with no fetch, existing-quote fetch and render.
- Extended `test_config_toggles.py` for the five new `/api/config` keys.

## [1.17.0] — 2026-07-05

### Added — feature toggles for Phase 12/13 additions
- Six new `FEATURE_*` env vars let you turn off any of the audit log, live time tracking, AR aging report, in-app notifications, recurring/retainer invoicing, and scheduling/dispatch calendar features independently, without touching code. All default `true` — upgrading changes nothing until you explicitly set one to `false`.
- Disabling a feature returns `503` from its API endpoints (matching the existing Stripe/email-to-ticket "exists but refuses" pattern) and hides its nav item/tab/section in the UI, rather than leaving dead UI that errors on every click.
- `write_audit()` and `create_notification()` are now centrally gated — when `FEATURE_AUDIT_LOG`/`FEATURE_NOTIFICATIONS` is off, every caller across the app (tickets, invoices, comments, appointments, inbound email, and the recurring-ticket/recurring-invoice background loops) silently no-ops, rather than needing a check at each of the ~15 call sites.
- Disabling notifications or recurring invoicing also stops their background loops (notification purge, recurring-invoice generation) from starting — no wasted cycles polling for a disabled feature.
- New `GET /api/config` endpoint exposes the six toggles (no secrets) so the frontend can render its nav/tabs to match; fetched once at login alongside the user profile.
- The timer feature's historical-data safeguard (a running/completed timer's `hour_logs` row surviving a ticket's autosave) is preserved even when the timer feature is later disabled — old timer data is never at risk from a toggle flip.

### Tests
- New `backend/tests/test_config_toggles.py` (13 tests): `/config` endpoint shape and auth, each of the six features' endpoints returning 503 when disabled, `write_audit`/`create_notification` no-op verification via a real call site, and confirmation that unrelated features (e.g. the other three reports) are unaffected by a neighboring toggle.
- Extended `ReportsPage.test.jsx`/`InvoicesPage.test.jsx`: AR Aging / Recurring tabs disappear when their feature flag is off.

## [1.16.0] — 2026-07-05

### Added — scheduling/dispatch calendar
- New **Schedule** page (staff nav): a day/week calendar for assigning technicians to on-site appointments. Drag a ticket from the "Unscheduled Tickets" sidebar onto a time slot to create a one-hour appointment; drag an existing appointment block to a new slot/technician to reschedule; cancel from the appointment block directly. Built with plain HTML5 drag-and-drop (matching the existing ticket board view's pattern) — no new frontend dependency.
- **Appointments are independent of ticket assignment** — a ticket can have zero, one, or many scheduled appointments (e.g. an initial visit plus a follow-up), tracked in a new `Appointment` model rather than reusing `Ticket.assigned_to`.
- Scheduling/rescheduling/cancelling an appointment notifies the assigned technician and writes an entry to the ticket's existing Activity/audit log (`appointment_scheduled` / `appointment_rescheduled` / `appointment_cancelled`) — no new UI needed for that, it surfaces through the audit trail already built in a previous release.
- **Known v1 limitations, deliberately deferred**: no double-booking validation (two overlapping appointments for the same technician are both allowed) and no technician availability/working-hours/PTO modeling.
- New table `appointments` (migration `0027`), new `/api/appointments` CRUD endpoints, and a new `has_appointment` filter on `GET /api/tickets` (used to populate the "Unscheduled Tickets" sidebar without a separate endpoint).

### Tests
- New `backend/tests/test_appointments.py` (9 tests): CRUD, range-query filtering, technician notification on create, audit log entries for create/reschedule/cancel with correct old/new values, validation (end before start, missing ticket).
- Extended `backend/tests/test_tickets.py`: `has_appointment` filter correctly separates scheduled from unscheduled tickets.
- New `src/__tests__/SchedulePage.test.jsx`: renders the unscheduled sidebar; simulates a drag-and-drop onto a time slot and asserts the appointment is created with the correct ticket/technician.

## [1.15.0] — 2026-07-05

### Added — recurring/retainer invoicing
- New **Recurring** tab on the Invoices page (admin only): schedule an invoice to auto-generate on a daily/weekly/monthly/quarterly interval, for managed-services retainers. Each schedule has a full line-item template (same shape as a normal invoice's lines), reused verbatim (or with an optional `{month}` token interpolated, e.g. "Retainer — {month}" → "Retainer — July 2026") on every invoice it generates.
- **`auto_send` toggle** per schedule (default off): off generates the invoice as a Draft for review; on emails it to the client immediately, using the exact same send logic as the manual "Send Invoice" button (extracted into a shared `_send_invoice_email` helper so the template/status-flip logic lives in one place, not duplicated).
- Recurring invoice schedules are **admin-only** to create/edit/delete — stricter than the existing recurring-ticket schedules (any staff can create those), since this feature touches client billing and can auto-email clients unattended.
- Generated invoices are attributed to `System (recurring)` in the audit trail, same convention as recurring tickets.
- New tables `recurring_invoices`/`recurring_invoice_lines` (migration `0026`), new `/api/recurring-invoices` CRUD endpoints, and a new background loop (`recurring_invoice_loop`, every 5 minutes) alongside the existing recurring-ticket loop.

### Tests
- New `backend/tests/test_recurring_invoices.py` (12 tests): CRUD with admin-only enforcement on all five endpoints, `_fire_due_recurring_invoices()` invoked directly — creates invoice + lines, advances `next_run`, writes the audit row; `auto_send` off/on behavior (mocking `mail._send`, never a real SMTP call); `{month}` interpolation; regression test confirming manual "Send Invoice" still works after the shared-helper extraction.
- Extended `src/__tests__/InvoicesPage.test.jsx`: Recurring tab renders schedules from the API.

## [1.14.0] — 2026-07-04

### Added — email-to-ticket (inbound intake)
- Clients can now reply directly to any ticket notification email and have their reply threaded onto the same ticket — the inbound webhook matches the `[TKT-YYYY-NNNNN]` tag already present in every outbound notification's subject line. Emails with no matching tag (or a tag that no longer resolves to a real ticket) automatically create a brand-new ticket instead of erroring.
- Client-authored comments (from inbound email) render with a **Client** badge in the ticket's comment thread and can only be deleted by an admin, never by an arbitrary technician.
- New `POST /api/inbound-email/{secret}` webhook, compatible with Postmark's inbound-parse payload shape. Zero-auth by design (like the Stripe webhook) — a shared secret in the URL path is the sole gate, since Postmark's inbound webhooks don't support signature verification the way Stripe does. Wrong or missing secret returns 404 (not 401/403) so the endpoint's existence is never confirmable. Idempotent on webhook retries via the email's `Message-ID`.
- **Trust tradeoff, documented in code**: a reply is threaded onto its ticket regardless of whether the sender's address matches the ticket's `client_email` — CCed staff, forwarded threads, and client staff turnover are all legitimate reasons for a different address to reply, and rejecting risks silently dropping a real client reply. Since these comments are always non-internal and never touch billing/internal notes, the residual risk is client-visible-comment noise, not data exposure.
- Schema: `TicketComment.author_id` is now nullable (null = non-staff author), plus new `author_label` (display name/email) and `external_message_id` (webhook idempotency) columns. `Ticket.created_by` is also now nullable, for tickets auto-created from an unmatched inbound email. New `INBOUND_EMAIL_SECRET` env var (optional — leave blank to disable the feature, matching every other optional-integration pattern in this app). Migration `0025`.

### Tests
- New `backend/tests/test_inbound_email.py` (8 tests): secret gate, threading onto an existing ticket, new-ticket fallback (both "no tag" and "tag not found" cases), sender-mismatch-still-threads, webhook idempotency, malformed-payload 400.
- Extended `backend/tests/test_comments.py`: outer-join regression (client-authored comments appear in the list), non-admin cannot delete a client-authored comment, admin can.

## [1.13.0] — 2026-07-03

### Added — in-app notification center
- New **bell icon** in the topbar (staff app) shows an unread-count badge, polling every 30 seconds. Clicking it opens a dropdown of recent notifications; clicking a notification marks it read and navigates to the ticket. "Mark all read" clears the badge.
- Notifications fire on: being assigned a ticket (on create), being **reassigned** to a ticket (independent of whether its status also changed — this closes a real gap in the existing email notifications, which only ever fire on status change), a status change on a ticket assigned to you, and an internal comment posted on a ticket assigned to you by someone else (you're never notified of your own comments). This is intentionally simpler than @mention parsing — no `@name` syntax, just "internal comment on your ticket" — full mention parsing is deferred.
- In-app notifications are a separate system from email notifications, not a replacement — the two now have independent, appropriately different noise thresholds.
- **Retention**: a new hourly background task purges read notifications older than 90 days (unread notifications are never purged, regardless of age), mirroring the existing refresh-token purge loop.
- New table `notifications` (migration `0024`), new endpoints `GET /api/notifications`, `GET /api/notifications/unread-count`, `POST /api/notifications/{id}/read`, `POST /api/notifications/read-all`.

### Tests
- New `backend/tests/test_notifications.py` (10 tests): assignment/reassignment/status-change/comment triggers, self-notification guard, per-user scoping, mark-read ownership check, mark-all-read, unread-count, purge-deletes-old-read-only.
- New `src/__tests__/NotificationBell.test.jsx` — badge count, dropdown rendering, click-marks-read-and-navigates.

## [1.12.0] — 2026-07-03

### Added — online payments via Stripe
- The portal's **Pay Now** button (shipped as a placeholder in v1.8.1) now creates a real Stripe Checkout Session and redirects the client to Stripe's hosted payment page for the invoice's outstanding balance. On success, a Stripe webhook records the payment automatically and the invoice auto-marks Paid (reusing the same auto-mark-paid rule as manual payments), which in turn closes its linked tickets exactly as a manual full payment does.
- **New `STRIPE_SECRET_KEY` / `STRIPE_PUBLISHABLE_KEY` / `STRIPE_WEBHOOK_SECRET` env vars** (all optional — leave blank and the feature no-ops with a "coming soon" message, same as before). New `PORTAL_URL` env var for building the Stripe redirect URLs.
- `nginx.portal.conf` gained a new `/api/payments/webhook` location block, since Stripe's webhook has to reach the app from the public internet and the portal's nginx is the only internet-facing one in this deployment (the staff app intentionally stays off the public network). Picked up automatically by `./upgrade.sh` (rebuilds the image from source) — no manual server config edit needed.
- `InvoicePayment.recorded_by` is now nullable — Stripe-recorded payments have no human recorder (`method="stripe"`, `recorded_by=NULL`). Any code displaying "recorded by" must handle null (shown as "Stripe" going forward).
- New `stripe_payment_intent_id` (unique) on `invoice_payments` for webhook idempotency — Stripe retries webhook delivery, and a replayed event no longer double-records the payment. New `stripe_checkout_session_id` on `invoices` for reliable invoice lookup from the webhook. Migration `0023`.
- New backend endpoints: `POST /api/portal/invoices/{id}/checkout` (creates the Checkout Session, portal-tenant-scoped, re-validates payability server-side — never trusts the frontend gate as the authorization boundary) and `POST /api/payments/webhook` (Stripe signature-verified, the only unauthenticated endpoint in the app; refuses to accept anything if `STRIPE_WEBHOOK_SECRET` isn't configured, rather than accepting unverified payloads).
- Scope: full invoice balance only — no partial payments or fee pass-through via Stripe in this release.

### Tests
- New `backend/tests/test_payments.py` (8 tests): checkout session creation, cross-tenant rejection, already-paid rejection, missing-config 503, invalid webhook signature, successful webhook payment recording with null `recorded_by`, webhook idempotency on replay. Stripe's SDK is mocked throughout — no real Stripe calls.
- New `src/__tests__/PortalApp.test.jsx` — first component-level test for the portal SPA; verifies Pay Now creates a checkout session and redirects to Stripe.

## [1.11.0] — 2026-07-03

### Added — AR aging report
- New **AR Aging** tab on the Reports page (admin only): outstanding receivables bucketed into Current / 1-30 / 31-60 / 61-90 / 90+ days overdue, as of a chosen date (defaults to today). Shows bucket totals with counts, a grand total outstanding, and a detail table of every overdue invoice with days overdue and balance. CSV export included, matching the existing report pattern.
- Paid and Void invoices are excluded; invoices with a zero balance (fully covered by partial payments but not yet marked Paid) are also excluded to avoid noise.
- New endpoints `GET /api/reports/ar-aging` and `GET /api/reports/ar-aging/csv` in the existing `reports.py` router.

### Tests
- New AR aging tests in `backend/tests/test_reports.py`: bucket-boundary correctness at 30/31/60/61/90/91 days overdue, Paid/Void/zero-balance exclusion, admin-only gate, CSV smoke test.
- New `src/__tests__/ReportsPage.test.jsx` — first test coverage for the Reports page; covers the AR Aging tab rendering bucket and invoice data from the API.

## [1.10.0] — 2026-07-03

### Added — live time tracking
- Tickets now support a **start/stop timer** in the Hours Log section as an alternative to manual hour entry. Starting a timer creates a running `hour_logs` row; stopping it computes elapsed hours automatically. One running timer per ticket (not per technician) in this release.
- Timer-originated rows are shown read-only in a separate list from manually-entered rows, and both are summed into the ticket's total hours/price. A running timer contributes $0 to the total until stopped — you're not billed for a timer still ticking.
- **Fixed a latent bug this feature would otherwise have hit**: `PUT /tickets/{id}` used to unconditionally delete and recreate every `hour_logs` row for a ticket on every save (including autosave), driven entirely by the frontend's manual-entry payload. A timer running in the background — invisible to that payload — would have been silently deleted by the next autosave. The update endpoint now only replaces manually-entered rows (`started_at IS NULL`); timer rows are owned exclusively by the new timer endpoints.
- New endpoints: `POST /api/tickets/{id}/timer` (start), `POST /api/tickets/{id}/timer/stop`, `GET /api/tickets/{id}/timer/active`. New columns on `hour_logs`: `started_at`, `ended_at`, `is_running` (migration `0022`).

### Tests
- New `backend/tests/test_timer.py` (8 tests), including a regression test that starts a timer, then simulates a full ticket autosave, and asserts the running timer row survives untouched.

## [1.9.0] — 2026-07-03

### Added — immutable ticket audit log
- Every ticket now keeps an **Activity** trail: who created it, who changed its status, assignee, or any other tracked field, and who changed its price (via service lines, hour logs, or travel fee) — with old/new values and a timestamp. Visible to all authenticated staff at the bottom of the ticket editor, below Comments.
- The audit log is **write-once** — there is no update or delete endpoint for it, by design. It complements Comments rather than replacing them.
- Billing-driven ticket changes (e.g. marking an invoice Paid, which auto-closes its linked tickets) are attributed to the staff member who triggered the invoice action, not to an anonymous "System" actor. Recurring-ticket auto-creation is attributed to `System (recurring)` since no human is in the loop there.
- New table `audit_logs` (migration `0021`), new endpoint `GET /api/tickets/{id}/audit`, new shared `backend/app/audit.py` helper used by the tickets and invoices routers.

### Tests
- New `backend/tests/test_audit.py` (8 tests): created/status/assignee/price entries, assignee changes never also emit a generic field-changed entry, no write endpoints exist, technicians can view, 404 on missing ticket, 401/403 unauthenticated.
- Extended `backend/tests/test_invoices.py`: marking an invoice Paid attributes the resulting ticket status-change audit entry to the recording user.

## [1.8.1] — 2026-07-03

### Added — client portal "Pay Now" (Stripe-ready placeholder)
- Invoice detail pages in the client portal now show a **💲 Pay Now** button and a prominent **Balance Due** call-to-action whenever the invoice has an outstanding balance and isn't already Paid or Void. For now it shows a "coming soon — please contact us" message; the click handler is the single spot where Stripe Checkout will be wired in later (create a Checkout Session on the backend and redirect).
- Extracted the payability rule into `src/portal/helpers.js` (`isInvoicePayable`) with unit tests.

### Verified (already working, no change needed)
- Clients can see their invoices (list with status, total, paid, and balance), open any invoice, and download its PDF.
- Paid/unpaid state is clear from the status badge (Draft / Sent / Paid) plus the Paid and Balance Due amounts on both the list and detail views. Voided invoices are hidden from the portal entirely.

## [1.8.0] — 2026-07-02

### Added — invoices now have their own pages (like tickets)
- Each invoice is now a routed page with its own URL, matching how tickets work:
  - `/invoices` — the list
  - `/invoices/new` — create a new invoice
  - `/invoices/:invoiceId` — view/edit a specific invoice
- Clicking an invoice row (or **Edit**) navigates to that invoice's page; **+ New Invoice** goes to `/invoices/new`; saving or cancelling returns to the list. Invoice pages are now bookmarkable and browser back/forward works. "Create invoice from ticket" opens `/invoices/new` pre-filled.
- The editor now loads its own data by URL (fetches the invoice for `:invoiceId`), so the list component is list-only.

### Tests
- New `src/__tests__/InvoicesPage.test.jsx` — list renders rows, `/invoices/new` shows the create form without fetching, `/invoices/:id` fetches and renders the invoice.

## [1.7.2] — 2026-07-02

### Fixed / Hardened
- **A ticket can no longer be invoiced twice** — the picker already hid invoiced/paid tickets, but the attach endpoint didn't enforce it, so a stale picker, a second browser tab, or a direct API call could add an already-billed ticket to a second invoice and double-bill it. `POST /invoices/{id}/tickets` now rejects the request with **409 Conflict** (listing the offending ticket IDs) if any ticket is already `invoiced` or `paid` on another invoice. Validation happens up-front so the request is atomic — nothing is partially attached. Re-sending a ticket already on the *same* invoice remains a harmless no-op.
- Frontend surfaces the server's reason (e.g. "Already invoiced…") instead of a generic error, and refreshes the picker so the stale ticket disappears. During new-invoice creation, a ticket-attach failure no longer reports the whole invoice save as failed — the invoice still completes and only the ticket issue is shown.

### Tests
- Added coverage: attaching an already-invoiced ticket to a second invoice → 409; attaching a paid ticket again → 409; re-attaching to the same invoice is a no-op (no duplicate lines).

## [1.7.1] — 2026-07-02

### Changed — invoicing workflow tied to ticket status
- **Only Resolved tickets can be invoiced** — the invoice ticket picker (both during creation and when editing an invoice) now lists only tickets whose workflow status is *Resolved*. Open / In Progress / Awaiting Client / On Hold tickets are no longer offered for billing.
- **Invoice paid → ticket Closed** — when an invoice is marked Paid (via status change, auto-pay on full payment, or the "Mark All Tickets Paid" button), its linked tickets are now set to workflow status **Closed** in addition to billing status **Paid**. Paid work is fully done.
- Picker labels updated to say "Resolved Tickets" / "No resolved, unbilled tickets for this client" so it's clear why non-resolved tickets don't appear.

Full lifecycle: a ticket is worked to **Resolved** → appears in the invoice picker → added to an invoice becomes **Invoiced** → invoice paid becomes **Paid + Closed**. Removing it from an invoice (or deleting the invoice) returns it to **Unbilled**.

### Tests
- Added coverage: picker excludes non-Resolved tickets; marking an invoice paid closes its tickets; bulk mark-paid closes tickets.

## [1.7.0] — 2026-07-02

### Fixed
- **Tickets stuck showing "invoiced"/"paid" after their invoice was deleted** — deleting an invoice removed the ticket↔invoice join rows (CASCADE) but never reset the ticket's `billing_status`, so tickets displayed as invoiced/paid with no invoice behind them. `delete_invoice` now reverts each affected ticket to `unbilled` (unless it's still linked to another invoice). Migration 0020 reconciles existing data by re-deriving every ticket's billing status from its real invoice links (no link → unbilled, linked → invoiced, on a Paid invoice → paid).

### Added
- **Billing status on the board (kanban) view** — ticket cards now show a "🧾 Invoiced" (blue) or "💲 Paid" (green) chip, matching the list view and ticket editor. Unbilled tickets show no chip.

### Behaviour (already correct, now consistent everywhere)
- A ticket becomes **Invoiced** when added to an invoice, and **Paid** when that invoice is marked Paid (or its tickets are bulk-marked paid). Removing a ticket from an invoice, or deleting the invoice, returns it to **Unbilled**.

### Tests
- Added coverage for invoice deletion reverting ticket billing status (both invoiced and paid cases).

## [1.6.9] — 2026-07-02

### Fixed
- **New-invoice ticket picker showed no unbilled tickets** — the `GET /invoices/unbilled-tickets` route (used while *creating* an invoice, before it has an ID) was registered *after* the dynamic `GET /invoices/{invoice_id}` route, so FastAPI matched the request as `invoice_id="unbilled-tickets"` and returned 404 "Invoice not found". The picker silently rendered "No unbilled tickets for this client." Moved the static route ahead of the dynamic one so it resolves correctly, and added a comment warning against reintroducing the ordering. (The edit-existing-invoice picker at `/invoices/{id}/unbilled-tickets` was never affected.)

### Tests
- Added direct coverage for `GET /invoices/unbilled-tickets` (by `client_id`, company-wide scope, and by `client_name`) — the endpoint previously had no tests, which is how the route-shadowing bug went unnoticed.

## [1.6.8] — 2026-07-02

Hardened the client-deletion foreign keys at the database level (previously only worked around in application code).

### Changed
- **`tickets.client_id` and `recurring_tickets.client_id` now use `ON DELETE SET NULL`** at the database level, matching the model definitions. Deleting a client now nulls these references automatically instead of relying solely on application code — the database enforces it directly (Alembic migration 0019). The models were updated to declare the same `ondelete` rule so `create_all` and the migrations stay in sync. The explicit nulling added in 1.6.6 is retained as defense-in-depth (covers the window before the migration runs).

### Tests
- Added `test_fk_constraints.py` — spins up an isolated SQLite engine with foreign-key enforcement **on** (the shared test DB has it off) and asserts, via a raw SQL delete that bypasses both the ORM and the application code, that deleting a client nulls the ticket/recurring-ticket references and preserves the denormalised client-name snapshot.

## [1.6.7] — 2026-07-02

Full bug sweep across the backend routers and frontend. Fixed three issues; verified auth, portal tenant-isolation, file uploads, reports, and money math are sound.

### Fixed
- **CSV ticket export crashed for month-end `date_to`** — the export built its exclusive upper bound with `date_to.day + 1`, which throws `ValueError` (and returns a 500) whenever `date_to` is the last day of a month (e.g. June 30 → "day 31"). It now advances the bound with a `timedelta`, so month and year roll over correctly.
- **Editing a user onto an existing email returned a 500** — `PUT /users/{id}` had no uniqueness check (only user *creation* did), so setting a duplicate email hit the DB unique constraint and surfaced as a server error. It now returns a clean 409 Conflict.
- **Admins could lock themselves out from the user edit form** — `PUT /users/{id}` now refuses to deactivate your own account or remove your own admin role (the delete endpoint already blocked self-deactivation; the edit path did not).

### Hardened
- Frontend `fmt()` money formatter now renders `$0.00` instead of `$NaN` when handed a missing/undefined value.

### Verified (no change needed)
- Portal endpoints enforce company-scoped tenant isolation on every ticket/invoice read.
- Attachment and document uploads store files under server-generated UUID names (no path traversal) with type/size limits.
- Recurring-ticket scheduling rolls over December → January correctly.
- Revenue/SLA report divisions are all guarded against divide-by-zero.

## [1.6.6] — 2026-07-02

Cross-domain integrity audit of the tickets ↔ clients ↔ invoices relationships. Verified all foreign keys, deletion behaviour, and billing-status sync; fixed three genuine issues found.

### Fixed
- **Deleting a client with a recurring ticket failed** — `recurring_tickets.client_id` has a foreign key but no ORM relationship on the Client model, so the reference was never nulled and PostgreSQL rejected the delete with a foreign-key violation (500 error). `delete_client` now explicitly nulls recurring-ticket references before deleting. (Regular tickets were already handled correctly — their `client_id` is nulled and the denormalised client-name snapshot is preserved.)
- **Removing a ticket from an invoice left its charges behind** — detaching a ticket used to keep the imported `[TKT-…]` line items on the invoice while reverting the ticket to *unbilled*, so the invoice total still charged for it and the ticket could be billed again on another invoice (double-billing risk). Detach now deletes the ticket's imported lines and recomputes the invoice totals.
- **Attaching a ticket to an already-paid invoice** now marks that ticket *paid* (matching the invoice) instead of *invoiced*.

### Verified (no change needed)
- Deleting a ticket that is linked to an invoice correctly removes the join row (invoice and its historical line items survive).
- Deleting a client with invoices nulls `invoices.client_id` (SET NULL) and keeps the client-name snapshot.
- New tickets always default to `unbilled`.

## [1.6.5] — 2026-07-02

### Added
- **Billing status visible on tickets** — ticket list cards and the ticket editor header now show an "Invoiced" (blue) or "Paid" (green) badge when a ticket has been billed. Tickets still at *unbilled* show nothing (no badge clutter for the common case).

### Changed
- **Invoice → ticket status sync** — marking an invoice as **Paid** (manually via the Status field, or automatically when recorded payments cover the total) now immediately sets all linked tickets to *paid*. Changing an invoice back to Draft or Sent resets non-paid tickets to *invoiced*. This keeps ticket billing status always in sync with the invoice without requiring a manual "Mark All Paid" step.

## [1.6.4] — 2026-07-02

### Fixed
- **Unbilled tickets not appearing** — tickets created before migration 0018 had `NULL` for `billing_status` instead of `"unbilled"` (the `server_default` only applies to new rows). Both unbilled-ticket endpoints now treat `NULL` the same as `"unbilled"`. Migration 0018 also backfills any remaining `NULL` values on upgrade.

### Added
- **Business name search on invoices** — the "Bill To" client picker is now a live search input instead of a plain dropdown. Type any part of a company or contact name to filter; click a result to select it. A "✕ Clear" link resets the selection back to manual entry.

## [1.6.3] — 2026-07-02

### Fixed
- **Invoice ticket picker — company-wide scope** — unbilled tickets are now fetched for the entire company, not just the one contact selected on the invoice. All contacts who share the same company name are included, so a monthly support invoice for "Acme Corp" shows tickets raised by any Acme contact.

### Added
- **Ticket picker during new invoice creation** — the "Attach Unbilled Tickets" picker now appears as soon as you select a client while creating a new invoice (previously it was only available after the invoice was saved). Selected tickets are attached automatically when you click "Create Invoice".

## [1.6.2] — 2026-07-02

### Changed
- **Sidebar UI is now the only UI** — the classic top-nav shell has been removed. `AppNew` (sidebar layout) is always rendered; the `newUI` localStorage toggle, the "✦ NEW UI" badge, and the "Classic UI" sidebar button are all gone. No behaviour or feature changes — purely structural cleanup.

## [1.6.1] — 2026-07-02

### Changed
- **Ticket editor — company + contact picker** — the "Client Information" section now shows two dropdowns instead of free-text fields when clients exist. The first dropdown lists all companies (one entry per company, not one per contact). Selecting a company reveals a second "Contact" dropdown showing only that company's contacts. Choosing a contact sets the ticket's `client_id` to that contact's record and fills Name / Phone / Email / Address below as a read-only summary. Switching the company clears the contact. Tickets without a linked client still fall back to the four editable text fields.

## [1.6.0] — 2026-07-02

### Added
- **Multi-ticket invoicing** — an invoice can now be linked to multiple tickets from the same client. A "Linked Tickets" panel appears on any existing invoice with a client assigned. From there you can:
  - Browse and checkbox-select all unbilled tickets for that specific client (other clients' tickets are never shown)
  - Click **+ Add Selected** to pull the selected tickets' service lines and hour logs in as invoice line items (automatically grouped with the ticket ID as prefix); invoice totals recalculate immediately
  - Remove a previously linked ticket from the invoice (its lines stay on the invoice but the ticket reverts to *unbilled*)
  - Click **✓ Mark All Tickets Paid** to bulk-set all linked tickets to *paid* billing status in one step
- **`billing_status` on tickets** — tickets now track `unbilled` (default) → `invoiced` (when added to a draft invoice) → `paid` (when the invoice is settled and you confirm). This lets you filter "what needs billing this month" from the tickets list.
- **`invoice_tickets` join table** — replaces the old single `ticket_id` column on invoices with a proper many-to-many relationship. Existing single-ticket links are migrated automatically (Alembic migration 0018).
- Invoice PDF and email now list all linked ticket IDs in the Invoice Details section.

## [1.5.18] — 2026-07-02

### Fixed
- **Adding contact while Edit Business was open created a new business** — the contacts section (including + Add Contact) is now hidden while the Edit Business form is open, so the two forms can never be active simultaneously. Clicking "Edit Business" also clears any open Add Contact form.
- **No way to delete a business** — a Delete button now appears in each company group header alongside "Edit Business". Deleting a business removes the primary record; contacts under that business should be deleted or reassigned separately.
- **Business count included contacts** — the "Business" section header count now shows the number of companies only, not companies + contacts.

## [1.5.17] — 2026-07-02

### Fixed
- **Version number visible in nav bar** — the running version (e.g. `v1.5.17`) now appears in the top-right of the staff nav bar. It is fetched from `/api/version/check` after login so it always reflects what is actually running on the server.
- **VERSION file missing inside Docker** — the backend Dockerfile previously built from the `./backend` context, which excluded the repo-root `VERSION` file. The build context is now the repo root (`.`) so `VERSION` is copied into `/app/VERSION` and the backend reads the correct version instead of "unknown".

## [1.5.16] — 2026-07-02

### Changed
- **Skeleton loading screens** — replaced plain "Loading…" text and spinners with animated shimmer skeletons on the four highest-visibility loading states: staff ticket list (card-shaped rows), ticket editor (field blocks), portal ticket table, and portal invoice table. The shimmer sweeps left-to-right at 1.4s to signal active loading.

## [1.5.15] — 2026-07-02

### Changed
- **Document categories expanded** — replaced the old two-value Internal / Client-Facing with 9 purpose-built categories matching the service model:
  - Assessment & Diagnostic Services
  - Setup & Implementation Services
  - Migration Services
  - Recurring / Retainer Services
  - On-Demand Support & Advisory
  - Specialized / Infrastructure Services
  - Policy / Fee Documents
  - Client-Facing Summary
  - Documents Clients Need to Sign / Approve (cross-cut view — any document with `requires_signature = true` appears here regardless of its primary category)
- **Migration 0017** — widens `documents.category` column from `String(20)` to `String(60)` and remaps existing `internal` records to `on_demand_support`.

## [1.5.14] — 2026-07-02

### Changed
- **Documents grouped by category** — the Document Library now displays documents in collapsible sections (Internal / Client-Facing) instead of a flat table. Each section header shows the document count and can be collapsed independently. The category filter dropdown is removed since categories are now always visible as separate groups. Search and ticket-type filter still apply across all groups.

## [1.5.13] — 2026-07-02

### Changed
- **SLA deadlines skip weekends for non-Urgent priorities** — High, Medium, and Low SLA clocks now advance through business time only (Mon–Fri), skipping Saturday and Sunday. Urgent tickets continue to use wall-clock time so they are never delayed. A ticket created Friday at 22:00 with High priority (4h response) will be due Monday at 02:00 instead of Saturday at 02:00.

## [1.5.12] — 2026-07-02

### Security
- **Portal idle timeout** — client portal now auto-logs out after 30 minutes of inactivity (no mouse, keyboard, pointer, or scroll events). Matches the existing idle timeout already in place on the staff app. The timer resets on any user activity and triggers a clean logout (tokens cleared, refresh token revoked on the server).

## [1.5.11] — 2026-06-30

### Security
- **Slug validation now Pydantic-native** — `validate_slug` converted from a manually-called `@classmethod` to a proper Pydantic `@field_validator`. Slug format is now enforced automatically on deserialization for every code path, not only where the caller remembered to invoke it.
- **Refresh endpoints rate-limited** — both staff (`/api/auth/refresh`) and portal (`/portal/auth/refresh`) refresh endpoints now have a 30/min per-IP limit, closing the unlimited token-refresh attack surface.
- **Ticket export restricted to admin** — `GET /api/tickets/export` (full CSV dump of all tickets and client data) now requires `require_admin`. Previously any authenticated staff user could download the entire dataset.

## [1.5.10] — 2026-06-30

### Security
- **Staff password validation** — `UserCreateIn` and `UserUpdateIn` now enforce `min_length=8, max_length=128` and `min_length=1` on name, matching the constraints already in place for portal users. Previously a 1-character password could be set via API even if the frontend enforced length.
- **CORS tightened** — replaced `allow_methods=["*"]` and `allow_headers=["*"]` with explicit allowlists (`GET, POST, PUT, PATCH, DELETE, OPTIONS` and `Authorization, Content-Type`).
- **Full security audit passed** — verified: JWT token type isolation (portal tokens rejected by staff endpoints and vice versa), all endpoints protected with `get_current_user` or `require_admin`, no SQL injection (100% SQLAlchemy ORM), XSS escaping on all print/PDF output, refresh token rotation, setup lock, rate limiting on both login endpoints. `npm audit` and `pip-audit` both clean.

## [1.5.9] — 2026-06-30

### Fixed
- **Portal login failing for contact-linked users** — after the fix that stores portal users against their own contact record (not the primary), the login slug-scope check was still filtering by `client_id == primary.id` only. It now resolves all client IDs in the company group and uses `.in_()`, so any contact-linked portal user can log in via the company slug.
- **Cross-client session check broken for contacts** — `getClientBySlug` now returns `member_ids` (all client IDs in the company group). The frontend session validation checks `me.client_id` against the full `member_ids` list instead of just the primary record's id.

## [1.5.8] — 2026-06-30

### Fixed
- **Portal user linked to their own contact record** — when adding a portal user for a business contact, `client_id` is now set to the selected contact's id (not the primary/business record). This means tickets created by that user are attributed to them specifically, while the company-group scoping ensures all company users still see all tickets.
- **Portal ticket creation uses company primary for address/phone** — even when the portal user's `client_id` is a contact record, the ticket correctly pulls address and phone from the primary business record (lowest id in the company group).

## [1.5.7] — 2026-06-30

### Fixed
- **Portal ticket/invoice visibility** — tickets and invoices created against any contact in a business group are now visible in the portal. The portal user is scoped to the primary record (slug holder), but tickets can be filed against any member (contact) of the same company. The backend now resolves all client IDs sharing the same `company` name and filters by the full set, not just `pu.client_id`.
- **Portal ticket creation identifies the submitter** — tickets created from the portal now set `client_name` to "Company — Portal User Name" and `client_email` to the portal user's own email, so staff can see exactly who submitted the ticket rather than just the company name.
- **Invoice scoping** — same company-group fix applied to all three invoice endpoints (list, get, PDF).

## [1.5.6] — 2026-06-30

### Changed
- **New Ticket modal — two-step business client selection** — after picking a company, a Contact dropdown appears listing all contacts under that business. Selecting a contact sets `client_name` to "Company — Contact Name" and uses the contact's email/phone. If no contact is selected the ticket is assigned to the company directly. Residential clients work as before.

## [1.5.5] — 2026-06-30

### Fixed
- **New Ticket modal — client picker now matches business/residential model** — the picker previously showed all flat client records (including contacts under a business). It now deduplicates: each business company appears once (the primary record, lowest id in the company group), and residential clients appear individually. Selecting a business sets `client_name` to the company name and `client_type` to business automatically. The search matches on company name or email.

## [1.5.4] — 2026-06-30

### Added
- **Portal page** — dedicated top-level nav item (admin only) replacing the Settings tab; shows a client-first view where each client is an expandable card listing their portal users
- Each client card shows the portal URL (`/p/slug`), user count, and an inline slug editor — no need to go to the Clients page to set the slug
- Multiple portal users per client — each card has its own user table with add/edit/disable/delete; no limit on how many users a client can have
- "Show clients without portal" toggle — by default only clients with a slug or existing users are shown; checkbox reveals all clients to onboard new ones
- Portal tab removed from Settings page — all portal management is now on the dedicated Portal page

## [1.5.3] — 2026-06-30

### Security
- **Critical fix: cross-client session leak** — navigating from `/p/client-a` to `/p/client-b` while logged in as client-a showed client-b's data because the stored session was reused without checking ownership. `SlugPortal` now fetches both `portalMe()` and `getClientBySlug(slug)` in parallel on load and compares `me.client_id` against the slug's `client.id`; if they don't match the session is immediately cleared and the user is forced to log in to the correct portal.

## [1.5.2] — 2026-06-30

### Added
- **`frontend-portal` Docker service** — separate nginx container serving only the client portal; runs on `PORTAL_PORT` (default 8080); point your Cloudflare tunnel at this port
- `nginx.portal.conf` — portal-only nginx config: serves `portal.html` for `/p/*`, proxies only `/api/portal/` to the backend, returns 404 for all other `/api/*` routes so staff endpoints are unreachable from the portal instance
- `portal` build stage in `Dockerfile` — reuses the same Vite `dist/` as the staff app but copies `nginx.portal.conf` instead of `nginx.conf`
- `PORTAL_PORT` env var (default `8080`) controls which host port the portal service binds to
- `.env.example` updated with `PORTAL_PORT` and a comment explaining the Cloudflare setup

## [1.5.1] — 2026-06-30

### Changed
- Client portal URLs changed from `/portal` to `/p/:slug` — each client gets their own URL (e.g. `/p/acme-corp`)
- Portal login page shows the client's name fetched from the slug; wrong slug returns 404
- Login is scoped to the slug — a portal user can only authenticate against their own client's portal
- nginx `location /portal` changed to `location /p/` to serve `portal.html` for all client slugs
- `GET /api/portal/slug/:slug` — new public endpoint; returns client name for a slug so the login page can display it
- `POST /api/portal/auth/login` now accepts an optional `slug` field to scope login to a specific client
- `slug` field added to `Client` model — unique, optional, URL-safe (lowercase, hyphens); validated server-side with regex
- Alembic migration `0015_client_slug` — adds `slug` column + unique index to `clients` table
- Clients page — Portal Slug field on add/edit forms (auto-sanitises to lowercase + hyphens); Portal URL shown in expanded row view
- Settings → Client Portal tab — Portal URL column shows `/p/:slug` (or "no slug set" warning) for each account

## [1.5.0] — 2026-06-30

### Added
- **Client Portal** — a separate SPA at `/portal` where clients can log in and view their own tickets and invoices
- **Portal authentication** — dedicated JWT flow (`type: "portal"`) that is completely separate from staff tokens; portal tokens cannot access any staff endpoint; rate-limited login; refresh token rotation; auto-logout on expiry
- **Portal ticket list & detail** — clients see only tickets linked to their client record; read-only view showing status, priority, type, description, and SLA deadlines
- **Portal ticket submission** — clients can open new tickets via the portal; the ticket is created against their client record with the correct priority and SLA deadlines
- **Portal invoice list & detail** — clients see all non-void invoices with balance, payment history, and a PDF download button (authenticated, same print-ready HTML as the staff view)
- **Client Portal Accounts** — new "Client Portal" tab in Settings (admin only); create, edit, enable/disable, and delete portal login accounts; each account is linked to a client record
- `ClientPortalUser` and `PortalRefreshToken` models — separate tables from staff users; deleted automatically when a client is deleted
- Alembic migration `0014_client_portal` — `client_portal_users` and `portal_refresh_tokens` tables
- `POST /api/portal/auth/login` — portal login (rate-limited 10 req/min); issues `type: "portal"` JWT
- `POST /api/portal/auth/refresh` — portal token refresh with rotation
- `POST /api/portal/auth/logout` — revokes portal refresh tokens
- `GET /api/portal/auth/me` — returns current portal user
- `GET /api/portal/tickets` — list tickets scoped to the authenticated client
- `GET /api/portal/tickets/{id}` — ticket detail (enforces client ownership)
- `POST /api/portal/tickets` — submit a new ticket as a portal client
- `GET /api/portal/invoices` — list non-void invoices scoped to the authenticated client
- `GET /api/portal/invoices/{id}` — invoice detail with line items and payments
- `GET /api/portal/invoices/{id}/pdf` — authenticated invoice PDF for portal clients
- `GET /api/portal/accounts` — list portal accounts (admin only, optional `?client_id=` filter)
- `POST /api/portal/accounts` — create portal account (admin only)
- `PATCH /api/portal/accounts/{id}` — update name, email, password, or active status (admin only)
- `DELETE /api/portal/accounts/{id}` — delete portal account (admin only)
- `_build_invoice_html()` extracted from `invoice_pdf` route so it can be reused by the portal PDF endpoint
- `src/portal/` — new portal frontend directory with its own Axios client, API wrappers, and full React SPA
- `portal.html` — Vite multi-page entry point for the portal SPA
- Vite multi-page build configured in `vite.config.js` — both `index.html` and `portal.html` compiled to `dist/`
- nginx `location /portal` block — `try_files` to `portal.html` for client-side routing under `/portal`
- `src/api/portal.js` — admin API wrappers for portal account CRUD
- Expired portal refresh tokens purged by the existing hourly background task

## [1.4.2] — 2026-06-30

### Fixed
- Invoice PDF button did nothing: `invoicePdfUrl` had `/api/` prefix which doubled to `/api/api/` when passed through Axios (baseURL `/api`); removed prefix so URL is `/invoices/{id}/pdf`

## [1.4.1] — 2026-06-30

### Fixed
- Invoice PDF buttons returned 401: `window.open` opens a new tab without the JWT; replaced with `openPdfWithAuth` which fetches the HTML via Axios (with auth header) and writes it into a new window for printing
- Added `openPdfWithAuth(url)` helper to `src/api/client.js`

## [1.4.0] — 2026-06-30

### Added
- **Browser history / URL routing** — installed `react-router-dom`; each page now has its own URL path (`/`, `/tickets`, `/tickets/:id`, `/clients`, `/invoices`, `/recurring`, `/documents`, `/reports`, `/settings`); browser back/forward buttons work correctly, deep links load the right page on refresh, and navigating to a ticket URL directly fetches and displays that ticket
- `TicketEditorRoute` — new component that reads the ticket ID from the URL, fetches the ticket on mount, and renders `TicketEditor`; used in both classic and new UI shells
- `BrowserRouter` added in `main.jsx`; nginx `try_files` already covered SPA fallback so no nginx change needed

## [1.3.4] — 2026-06-30

### Fixed
- React error #310 (invalid hook call) crashing the ticket playbook section: `useState(false)` for `allDocsOpen` was declared after two early `return null` guards inside `PlaybookSection`, violating the rules of hooks; moved it to the top of the component with the other state declarations

## [1.3.3] — 2026-06-30

### Added
- **On Hold status** — new ticket status that pauses the SLA clock; changing status to "On Hold" triggers a justification modal requiring a reason before confirming; the justification is automatically posted as an internal comment prefixed with ⏸
- SLA panel shows "⏸ Paused — On Hold" badge (same yellow style as Awaiting Client) when ticket is on hold
- Migration `0013_on_hold_status` — adds "On Hold" to the `ticketstatus` PostgreSQL enum

## [1.3.2] — 2026-06-30

### Added
- **SLA pause on Awaiting Client** — when a ticket status is set to "Awaiting Client", both SLA clocks (Response and Resolution) are paused; when status changes back to any active status, the elapsed wait time is added to both deadlines so the technician isn't penalised for client delays
- SLA panel shows a yellow "⏸ Paused — Awaiting Client" badge and "Paused since..." timestamp while paused
- `sla_paused_at` column added to tickets table (migration `0012_sla_paused_at`)
- `sla_paused_at` exposed in `TicketOut` schema and frontend editor state

## [1.3.1] — 2026-06-30

### Changed
- Playbook & Documents section now splits documents into **Suggested** (documents with tags — expanded by default) and **All Documents** (untagged — collapsed by default); "All Documents" can be toggled open with a ▼ button

## [1.3.0] — 2026-06-30

### Added
- **Case document tracking** — in the ticket Playbook & Documents section, each document now has a checkbox to attach it to the case; attached documents show "Acknowledged" and (if requires_signature) "Signature obtained" checkboxes; a green "Case Documents" summary panel at the top of the section lists all attached docs with their status
- `ticket_documents` table — stores which documents are attached to each ticket, with `acknowledged` and `signature_obtained` flags and who noted them
- `GET/POST /api/tickets/{id}/documents` — list and attach documents to a ticket
- `PATCH /api/tickets/{id}/documents/{doc_id}` — update acknowledged/signature_obtained flags
- `DELETE /api/tickets/{id}/documents/{doc_id}` — detach a document from a ticket
- Alembic migration `0011_ticket_documents`

## [1.2.0] — 2026-06-30

### Added
- **Ticket autosave** — existing tickets save automatically 3 seconds after any change; a subtle "Saving…" / "✓ Saved" indicator appears next to the Save button; new (unsaved) tickets are unaffected
- **SLA Response completes on In Progress** — when a ticket status is changed to In Progress, the Response SLA row shows "Responded" in green with a full green bar instead of a countdown; Resolution SLA continues ticking

## [1.1.0] — 2026-06-30

### Added
- **Bulk document edit** — checkbox per row in the Document Library; "Select All / Deselect All" and "Edit X Selected" buttons appear when any are checked; modal lets you set category, ticket types, tags, and requires-signature across all selected documents at once; fields left blank keep each document's existing value
- **Tag-first document ordering in ticket playbook** — documents with tags now appear above untagged ones; within each group, ticket-type-specific documents appear before catch-all (no ticket type) documents

## [1.0.4] — 2026-06-30

### Fixed
- Bulk upload: removing a file with × while upload was in progress did not cancel it — the upload loop captured row state at start and couldn't see removals; fixed with a `rowsRef` that stays in sync with state so the loop checks live whether each row still exists before uploading it
- nginx `client_max_body_size` raised from 10 MB to 25 MB to match the backend 20 MB limit; `proxy_read_timeout` raised from 30s to 120s

## [1.0.3] — 2026-06-30

### Fixed
- Downloads silently doing nothing: `downloadWithAuth` uses the Axios client (baseURL `/api`) but URLs still had the `/api` prefix, resulting in double `/api/api/...` paths; removed `/api` prefix from `downloadUrl` in `documents.js`, `attachments.js`, and all three CSV URL builders in `reports.js`

## [1.0.2] — 2026-06-30

### Fixed
- All file downloads (document library, ticket attachments, report CSV exports) now send the JWT Authorization header; previously used bare `<a href>` links which the browser opens without headers, causing 401 errors
- Added `downloadWithAuth(url, filename)` helper to `src/api/client.js` — fetches via Axios as a blob and triggers a browser save; used in DocumentsPage, App.jsx (playbook + attachments), and ReportsPage

## [1.0.1] — 2026-06-29

### Fixed
- File uploads failing: Docker named volumes mount as root, blocking writes by the non-root container user; backend container now runs as root to ensure `/app/uploads` is always writable
- `entrypoint.sh` now pre-creates `/app/uploads/documents` on startup so the directory exists before the first upload

## [Unreleased]

### Added
- **Reports page** — admin-only top-level nav item in both classic and new UI with three report tabs:
  - **Revenue** — total billed and paid per month, breakdown by client, outstanding balance; summary stat cards
  - **Technician** — tickets resolved, total hours logged, and total labour revenue per technician over a date range
  - **SLA Compliance** — % tickets resolved within SLA per priority (Urgent / High / Medium / Low); visual bar for each row; overall compliance score
- All three reports accept optional `date_from` / `date_to` filter and expose a CSV download
- `GET /api/reports/revenue` — revenue report JSON
- `GET /api/reports/revenue/csv` — revenue report CSV download
- `GET /api/reports/technician` — technician performance JSON
- `GET /api/reports/technician/csv` — technician CSV download
- `GET /api/reports/sla` — SLA compliance JSON
- `GET /api/reports/sla/csv` — SLA CSV download
- All report endpoints are admin-only
- `src/api/reports.js` — API wrappers and CSV URL helpers
- 16 new backend tests (164 total)

- **Update available notification** — a dismissible banner appears at the top of the page when a newer version is released; polls every 10 minutes; shows current vs latest version and a "View release →" link; instructions to run `./upgrade.sh`
- `GET /api/version/check` — returns `{ current, latest, update_available, release_url, configured }`; fetches latest GitHub release server-side using `GITHUB_TOKEN` (PAT); result cached 10 minutes; auth required
- `VERSION` file at repo root — single source of truth for the running version (`1.0.0`)
- `.env.example` — added `GITHUB_REPO` and `GITHUB_TOKEN` optional vars
- 5 new backend tests (186 total)

- **Form Templates** — admin-built reusable forms with typed fields (short text, long text/textarea, date, checkbox); templates scoped to ticket types; built via a "Form Templates" tab on the Documents page
- **Ticket Forms section** — inside each ticket, matching form templates appear under a "Forms" section; fill fields per-ticket, save to DB, reopen/edit at any time, print as a branded PDF
- `GET/POST /api/form-templates` — list and create form templates (admin create/update/delete; all users read)
- `GET/PUT/DELETE /api/form-templates/{id}` — manage individual templates
- `GET/POST /api/tickets/{id}/form-instances` — list and create filled form instances per ticket
- `GET/PUT/DELETE /api/form-instances/{id}` — manage individual instances
- Alembic migration `0010_form_templates` — `form_templates` and `form_instances` tables
- 17 new backend tests (181 total)
- Fixed document upload bug: Axios default `Content-Type: application/json` header overrode the multipart boundary; interceptor now strips it when body is `FormData`
- Bulk drag-and-drop upload zone on the Documents page — drop multiple files at once, edit name/category/ticket types per file before uploading

- **Document Library** — admin-only Settings tab to upload, tag, and manage internal and client-facing documents (PDF, Word, Excel, images, etc.); filter by category and ticket type; download and delete from the library
- **Playbook & Documents section on tickets** — surfaces matched documents automatically based on ticket type; split into Internal / Client-Facing categories with per-document download links; `requires_signature` flag shown when applicable
- `GET /api/documents` — list documents with optional `?category=` and `?ticket_type=` filters
- `POST /api/documents` — upload document (multipart, 20 MB limit); admin only for delete/update
- `GET /api/documents/{id}` — get document metadata
- `PUT /api/documents/{id}` — update metadata (admin only)
- `GET /api/documents/{id}/download` — download file
- `DELETE /api/documents/{id}` — delete document and file (admin only)
- Alembic migration `0009_documents` — `documents` table
- 17 new backend tests (148 total)

- **Payment tracking** — record partial or full payments against any invoice (amount, method, date, note); payments panel embedded in invoice editor; running balance displayed; invoice auto-marked Paid when fully settled
- **Invoice PDF** — "⬇ PDF" button opens a print-ready branded HTML invoice in a new browser tab; also available directly from the invoice list
- **Invoice email** — "✉ Send" button on invoice editor opens a modal to send the invoice by email with an optional message; invoice auto-promoted from Draft → Sent on send
- **Client statement** — "Statement" button per client row; modal shows all non-void invoices with total billed, total paid, and outstanding balance
- `DELETE /api/invoices/payments/{id}` — remove a payment record
- `GET /api/invoices/{id}/payments` — list payments for an invoice
- `POST /api/invoices/{id}/payments` — record a payment
- `GET /api/invoices/{id}/pdf` — branded invoice HTML (browser print)
- `POST /api/invoices/{id}/send` — send invoice by email (SMTP optional)
- `GET /api/clients/{id}/statement` — client billing statement
- `InvoiceOut` now includes `amount_paid` and `balance` computed fields
- Alembic migration `0008_invoice_payments` — `invoice_payments` table
- 13 new backend tests (131 total)

- `upgrade.sh` — one-command production upgrade script (`sudo ./upgrade.sh`)
- **File attachments** — upload screenshots and documents to tickets (PDF, images, Office, ZIP); 10 MB limit; stored in a Docker volume (`uploads_data`); downloadable directly from the ticket editor
- **Recurring tickets** — Recurring page in the nav; create/edit/delete schedules with daily/weekly/monthly/quarterly intervals; background worker fires due tickets every 5 minutes; shows next run date and last created ticket ID
- Alembic migration `0007_attachments_recurring` — `ticket_attachments` and `recurring_tickets` tables
- `/api/tickets/{id}/attachments` — upload, list attachments
- `/api/attachments/{id}/download` — file download endpoint
- `/api/attachments/{id}` — delete attachment
- `/api/recurring` — full CRUD for recurring ticket schedules
- 19 new backend tests (118 total)

## [0.2.0] — 2026-06-24

### Added
- **Clients page** — top-level nav item; full add/edit/delete with search and expandable rows (extracted from Settings)
- **Invoices page** — top-level nav item; create/edit/delete invoices with line items, tax presets (QC/ON/BC/AB/none), client picker, status filter (Draft / Sent / Paid / Void)
- **Create invoice from ticket** — button in ticket editor pre-populates invoice with services, labour, and travel from the ticket
- **SLA tracking** — response and resolution deadlines computed server-side at ticket creation; recalculated if priority changes; countdown badge on ticket list rows; dual progress bar panel in ticket editor sidebar
- **Dashboard home page** — default view after login; 6 stat cards, priority chart, status chart, My Active Tickets section, SLA at Risk section, Recent Open Tickets section; auto-refreshes every 60 seconds
- **Clickable dashboard** — stat cards and section "View all →" buttons navigate to the ticket list with the appropriate filter pre-applied (active, urgent, SLA breached, SLA warning, open)
- **Ticket export** — "⬇ Export" button in ticket list toolbar; filter by status, priority, client name, date range; downloads CSV with ticket details and computed totals
- Alembic migrations `0003_add_clients`, `0004_add_invoices`, `0005_add_sla_columns`
- `/api/invoices` — full CRUD endpoint
- `/api/dashboard` — aggregated dashboard data endpoint
- `/api/tickets/export` — filtered CSV export endpoint

### Changed
- Clients management moved out of Settings into its own top-level nav page
- Settings page now contains only Users (admin) and Change Password tabs
- Default view on login changed from ticket list to dashboard
- Logo click navigates to dashboard home

### Fixed
- Invoice status stored as `String(20)` + `CheckConstraint` instead of PostgreSQL enum to avoid `DuplicateObject` migration errors

## [0.1.0] — 2026-06-24

### Added
- FastAPI backend with PostgreSQL via SQLAlchemy + Alembic migrations
- JWT authentication with in-memory token storage, refresh rotation, auto-logout on 401
- Tickets API: list (search + status filter + pagination), create, get, update, delete
- Users API: list, create, update, deactivate (admin only); self-service password change
- Clients API: list, create, update, delete
- First-run setup wizard (`/api/setup/status` + `/api/setup/complete`)
- Rate limiting on `/api/auth/login` (10 req/min per IP via slowapi)
- `SECRET_KEY` strength validation at startup
- Structured JSON logging
- Health endpoint with DB liveness check
- Hourly background task to purge expired refresh tokens
- Multi-stage Dockerfiles for frontend and backend (`test` + `production` targets)
- `docker-compose.yml` with postgres, backend, frontend services and health checks
- nginx reverse proxy with `/api/` → backend routing
- Backend test suite: 35 tests
- Frontend test suite: 36 tests

## [0.0.1] — 2026-06-23

### Added
- React 18 + Vite SPA with ticket list, ticket editor, services catalogue, hour logs, travel fee
- Business and residential service catalogues
- PDF/print export per ticket via browser print API
- XSS protection: all user values escaped in print template via `esc()`
- Docker + nginx single-container deployment
