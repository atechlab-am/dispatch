import os
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL: str = os.environ["DATABASE_URL"]
SECRET_KEY: str = os.environ["SECRET_KEY"]
ALGORITHM: str = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
REFRESH_TOKEN_EXPIRE_DAYS: int = 7

# Comma-separated list of allowed CORS origins, e.g. "https://dispatch.example.com"
# Reverse proxies between the internet and this app (the bundled docker-compose nginx counts as 1).
# Used to find the real client IP in X-Forwarded-For for rate limiting — see app/ratelimit.py.
# 0 = not behind a proxy: use the socket peer and ignore X-Forwarded-For entirely.
TRUSTED_PROXY_COUNT: int = max(0, int(os.environ.get("TRUSTED_PROXY_COUNT", "0") or "0"))

_cors_raw: str = os.environ.get("ALLOWED_ORIGINS", "http://localhost:3000,http://localhost:5173")
ALLOWED_ORIGINS: list[str] = [o.strip() for o in _cors_raw.split(",") if o.strip()]

# SMTP — optional; if SMTP_HOST is unset, ticket notifications are skipped and sending an invoice or quote is refused
SMTP_HOST: str = os.environ.get("SMTP_HOST", "")
SMTP_PORT: int = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER: str = os.environ.get("SMTP_USER", "")
SMTP_PASSWORD: str = os.environ.get("SMTP_PASSWORD", "")
SMTP_FROM: str = os.environ.get("SMTP_FROM") or "dispatch@example.com"   # compose passes an empty value when unset
SMTP_TLS: bool = os.environ.get("SMTP_TLS", "true").lower() == "true"

# File uploads — mounted volume in production
UPLOAD_DIR: str = os.environ.get("UPLOAD_DIR", "/app/uploads")

# GitHub update notifications — optional
# Set GITHUB_REPO to "owner/repo" and GITHUB_TOKEN to a PAT with repo read scope
GITHUB_REPO: str = os.environ.get("GITHUB_REPO", "")
GITHUB_TOKEN: str = os.environ.get("GITHUB_TOKEN", "")

# Suite switcher — optional. Each var is the base URL of a sibling app; a
# switcher icon in the topbar links out to whichever of these are set (plain
# links only, no shared login — each app's own sign-in page).
# Leave a var unset/blank to hide that app from the switcher entirely.
SUITE_PULSE_URL: str = os.environ.get("SUITE_PULSE_URL", "").rstrip("/")
SUITE_TETHER_URL: str = os.environ.get("SUITE_TETHER_URL", "").rstrip("/")
SUITE_FOLIO_URL: str = os.environ.get("SUITE_FOLIO_URL", "").rstrip("/")
SUITE_FORGE_URL: str = os.environ.get("SUITE_FORGE_URL", "").rstrip("/")
SUITE_PASSVAULT_URL: str = os.environ.get("SUITE_PASSVAULT_URL", "").rstrip("/")
SUITE_SCOUT_URL: str = os.environ.get("SUITE_SCOUT_URL", "").rstrip("/")

# Stripe — optional; leave all three blank to disable online payments entirely.
# Keys come from the Stripe dashboard: Developers > API keys / Developers > Webhooks.
STRIPE_SECRET_KEY: str = os.environ.get("STRIPE_SECRET_KEY", "")
# ISO currency code used for Checkout sessions, and the only one the webhook will credit to an invoice.
STRIPE_CURRENCY: str = (os.environ.get("STRIPE_CURRENCY", "cad") or "cad").strip().lower()
STRIPE_PUBLISHABLE_KEY: str = os.environ.get("STRIPE_PUBLISHABLE_KEY", "")
STRIPE_WEBHOOK_SECRET: str = os.environ.get("STRIPE_WEBHOOK_SECRET", "")

# Public base URL of the client portal (no trailing slash) — used to build the
# Stripe Checkout success/cancel redirect URLs. Only needed if Stripe is configured.
PORTAL_URL: str = os.environ.get("PORTAL_URL", "http://localhost").rstrip("/")

# Inbound email (email-to-ticket) — optional; if unset, the inbound webhook
# always rejects with 404. Set to a long random value and put it in the
# webhook URL configured in your inbound email provider (e.g. Postmark).
INBOUND_EMAIL_SECRET: str = os.environ.get("INBOUND_EMAIL_SECRET", "")

# Backups to NAS over SMB — optional; if BACKUP_NAS_HOST is unset, the backup
# loop silently skips every cycle (no crash-looping on an unconfigured install).
BACKUP_NAS_HOST: str = os.environ.get("BACKUP_NAS_HOST", "")
BACKUP_NAS_SHARE: str = os.environ.get("BACKUP_NAS_SHARE", "")
BACKUP_NAS_PATH: str = os.environ.get("BACKUP_NAS_PATH", "dispatch-backups")
BACKUP_NAS_USERNAME: str = os.environ.get("BACKUP_NAS_USERNAME", "")
BACKUP_NAS_PASSWORD: str = os.environ.get("BACKUP_NAS_PASSWORD", "")
BACKUP_NAS_DOMAIN: str = os.environ.get("BACKUP_NAS_DOMAIN", "")
BACKUP_INTERVAL_HOURS: int = int(os.environ.get("BACKUP_INTERVAL_HOURS", "24"))
BACKUP_RETENTION_COUNT: int = int(os.environ.get("BACKUP_RETENTION_COUNT", "14"))

# Feature toggles — all optional, default enabled ("true"). Set to "false" to
# disable. Disabled endpoints return 503; disabled background loops don't
# start; write_audit()/create_notification() silently no-op regardless of
# which feature calls them when their own toggle is off.
FEATURE_AUDIT_LOG: bool = os.environ.get("FEATURE_AUDIT_LOG", "true").lower() == "true"
FEATURE_TIMER: bool = os.environ.get("FEATURE_TIMER", "true").lower() == "true"
FEATURE_AR_AGING: bool = os.environ.get("FEATURE_AR_AGING", "true").lower() == "true"
FEATURE_NOTIFICATIONS: bool = os.environ.get("FEATURE_NOTIFICATIONS", "true").lower() == "true"
FEATURE_RECURRING_INVOICING: bool = os.environ.get("FEATURE_RECURRING_INVOICING", "true").lower() == "true"
FEATURE_SCHEDULING: bool = os.environ.get("FEATURE_SCHEDULING", "true").lower() == "true"
FEATURE_QUOTES: bool = os.environ.get("FEATURE_QUOTES", "true").lower() == "true"
FEATURE_GLOBAL_SEARCH: bool = os.environ.get("FEATURE_GLOBAL_SEARCH", "true").lower() == "true"
FEATURE_CANNED_RESPONSES: bool = os.environ.get("FEATURE_CANNED_RESPONSES", "true").lower() == "true"
FEATURE_SLA_ESCALATION: bool = os.environ.get("FEATURE_SLA_ESCALATION", "true").lower() == "true"
FEATURE_SLA_TIERS: bool = os.environ.get("FEATURE_SLA_TIERS", "true").lower() == "true"
FEATURE_MATERIALS: bool = os.environ.get("FEATURE_MATERIALS", "true").lower() == "true"
FEATURE_BACKUPS: bool = os.environ.get("FEATURE_BACKUPS", "true").lower() == "true"
FEATURE_LEADS: bool = os.environ.get("FEATURE_LEADS", "true").lower() == "true"

# Two-factor auth (TOTP) — unlike every toggle above, this one defaults to
# DISABLED ("false"). It changes the login flow itself (adds a second step),
# so it must be an explicit opt-in rather than something that silently changes
# behavior for every existing deployment on upgrade.
FEATURE_2FA: bool = os.environ.get("FEATURE_2FA", "false").lower() == "true"

# API keys (Settings > API Keys) — personal keys for scripts and AI agents, sent as
# "Authorization: Bearer dsp_...". Also defaults to DISABLED: it adds a new way to authenticate,
# so an existing deployment must opt in. Turning it off makes every existing key stop working
# (they are kept, and work again if it is turned back on).
FEATURE_API_KEYS: bool = os.environ.get("FEATURE_API_KEYS", "false").lower() == "true"
# Longest lifetime a key can be given, in days (every key must expire).
API_KEY_MAX_DAYS: int = max(1, int(os.environ.get("API_KEY_MAX_DAYS", "365") or "365"))
# Active (unrevoked, unexpired) keys one user may hold.
API_KEY_MAX_PER_USER: int = max(1, int(os.environ.get("API_KEY_MAX_PER_USER", "10") or "10"))
# Requests per key (limits syntax, e.g. "300/minute"). Counted per backend worker process.
API_KEY_RATE_LIMIT: str = os.environ.get("API_KEY_RATE_LIMIT", "300/minute").strip() or "300/minute"

# Key that encrypts stored TOTP secrets. Optional: when unset it is derived from SECRET_KEY, as before, so
# replacing SECRET_KEY needs its old value in TOTP_ENCRYPTION_KEY_OLD, or every user has to re-enroll
# (docs/operations.md, "Replacing SECRET_KEY"). Set it to keep that independent. To rotate it, put
# the current value in TOTP_ENCRYPTION_KEY_OLD (comma-separated for several) and the new one in
# TOTP_ENCRYPTION_KEY; secrets are re-encrypted with the new key as each user next passes a 2FA check, after
# which the old value can be removed.
TOTP_ENCRYPTION_KEY: str = os.environ.get("TOTP_ENCRYPTION_KEY", "").strip()
TOTP_ENCRYPTION_KEY_OLD: list[str] = [k.strip() for k in os.environ.get("TOTP_ENCRYPTION_KEY_OLD", "").split(",") if k.strip()]
for _name, _vals in (("TOTP_ENCRYPTION_KEY", [TOTP_ENCRYPTION_KEY] if TOTP_ENCRYPTION_KEY else []),
                     ("TOTP_ENCRYPTION_KEY_OLD", TOTP_ENCRYPTION_KEY_OLD)):
    if any(len(v) < 32 for v in _vals):
        raise RuntimeError(f"{_name} must be at least 32 characters (try: openssl rand -hex 32)")

# Office time zone, for times the server writes into text (appointment notifications).
APP_TIMEZONE = os.environ.get("APP_TIMEZONE") or "America/Toronto"

# Payment term, in days, of invoices nobody fills in by hand: made by a schedule or from a quote.
INVOICE_DUE_DAYS: int = int(os.environ.get("INVOICE_DUE_DAYS") or 30)
