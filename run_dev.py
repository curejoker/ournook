"""Local development server.

Serves over HTTP on localhost, which browsers treat as a secure context, so Web Crypto and
service workers work without a TLS cert. NOT for production: cPanel runs the app through
passenger_wsgi.py. Session cookies are marked non-Secure here only because local dev is
plain HTTP; production keeps them Secure (see SECURITY.md §5).

Usage:  python run_dev.py   (then open http://localhost:5050)
"""

import os

from app import create_app

_PORT = int(os.environ.get("PORT", "5050"))

app = create_app(
    overrides={
        "IS_PRODUCTION": False,
        "SESSION_COOKIE_SECURE": False,
        "DATABASE_PATH": os.environ.get(
            "DATABASE_PATH", os.path.join(os.path.dirname(__file__), "appdata", "nook-dev.db")
        ),
        "ATTACHMENTS_PATH": os.environ.get(
            "ATTACHMENTS_PATH", os.path.join(os.path.dirname(__file__), "appdata", "attachments")
        ),
        "SECRET_KEY": os.environ.get("FLASK_SECRET_KEY", "dev-only-not-a-real-secret"),
        # Passkeys work on localhost (a secure context); localhost is a valid RP ID.
        "WEBAUTHN_RP_ID": os.environ.get("WEBAUTHN_RP_ID", "localhost"),
        "WEBAUTHN_RP_NAME": "Nook (dev)",
        "WEBAUTHN_ORIGIN": os.environ.get("WEBAUTHN_ORIGIN", f"http://localhost:{_PORT}"),
        # Return magic links in the response so they are testable without SMTP (dev only).
        "MAGIC_LINK_DEV_RETURN": True,
        # One-tap demo household on the sign-in screens (dev only; never in production).
        "DEV_DEMO_BUTTON": True,
    }
)

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=_PORT, debug=True)
