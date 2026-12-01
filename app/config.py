"""Configuration from environment variables (see .env.example). No secrets in code.

In dev, python-dotenv may load a local .env; in production set these in the cPanel
Python App environment.
"""

import os


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    ENV = os.environ.get("FLASK_ENV", "production")
    IS_PRODUCTION = ENV == "production"

    SECRET_KEY = os.environ.get("FLASK_SECRET_KEY")
    DATABASE_PATH = os.environ.get("DATABASE_PATH", "")
    APP_BASE_URL = os.environ.get("APP_BASE_URL", "")

    SMTP_HOST = os.environ.get("SMTP_HOST", "")
    SMTP_PORT = int(os.environ.get("SMTP_PORT", "465"))
    SMTP_USE_SSL = _env_bool("SMTP_USE_SSL", True)
    SMTP_USERNAME = os.environ.get("SMTP_USERNAME", "")
    SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
    SMTP_FROM = os.environ.get("SMTP_FROM", "")
    SMTP_FROM_NAME = os.environ.get("SMTP_FROM_NAME", "Nook")

    WEBAUTHN_RP_ID = os.environ.get("WEBAUTHN_RP_ID", "")
    WEBAUTHN_RP_NAME = os.environ.get("WEBAUTHN_RP_NAME", "Nook")
    WEBAUTHN_ORIGIN = os.environ.get("WEBAUTHN_ORIGIN", "")

    MAGIC_LINK_TTL_SECONDS = int(os.environ.get("MAGIC_LINK_TTL_SECONDS", "900"))
    INVITE_TTL_SECONDS = int(os.environ.get("INVITE_TTL_SECONDS", "604800"))
    SESSION_LIFETIME_SECONDS = int(os.environ.get("SESSION_LIFETIME_SECONDS", "2592000"))

    # Dev-only: return the magic link in the request response so it is testable without SMTP.
    # Ignored in production (the link is only ever emailed there).
    MAGIC_LINK_DEV_RETURN = _env_bool("MAGIC_LINK_DEV_RETURN", False)
    # Dev only: show a one-tap "open the demo household" button. Ignored in production.
    DEV_DEMO_BUTTON = _env_bool("DEV_DEMO_BUTTON", False)

    # Auth rate limiting (in-memory, per process; see SECURITY.md §5, PLAN.md F-008).
    RATELIMIT_AUTH_PER_MINUTE = int(os.environ.get("RATELIMIT_AUTH_PER_MINUTE", "10"))

    # Largest single ciphertext blob the API will accept (opaque, hostile until proven
    # otherwise; BEST_PRACTICES.md §1). 65536 bytes is ample for a list or item payload.
    MAX_BLOB_BYTES = int(os.environ.get("MAX_BLOB_BYTES", "65536"))

    # Encrypted file attachments (ADR-017). Blobs live OUTSIDE the web root; default next
    # to the database. Sizes are ciphertext bytes.
    ATTACHMENTS_PATH = os.environ.get("ATTACHMENTS_PATH", "") or os.path.join(
        os.path.dirname(DATABASE_PATH) if DATABASE_PATH else ".", "attachments"
    )
    MAX_ATTACHMENT_BYTES = int(os.environ.get("MAX_ATTACHMENT_BYTES", "10485760"))
    ATTACHMENT_QUOTA_BYTES = int(os.environ.get("ATTACHMENT_QUOTA_BYTES", "209715200"))

    # CSRF: double-submit cookie. Not HttpOnly by design (the client reads it to echo the
    # token in a request header); it carries no secret beyond the anti-CSRF nonce.
    CSRF_COOKIE_NAME = "nook_csrf"
    CSRF_HEADER_NAME = "X-Nook-CSRF"

    # Secure session defaults (SECURITY.md §5).
    SESSION_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
