"""Application factory. See ARCHITECTURE.md, SECURITY.md, CLAUDE.md.

Wires the auth and api blueprints, security middleware (CSP, HSTS, CSRF, rate limiting),
session configuration, and the client-rendered app shell. The server never reads content;
it serves ciphertext and the static PWA only.
"""

import secrets
from datetime import timedelta

# Load a local .env in development before config is read (no-op if python-dotenv or the
# file is absent). Production sets real environment variables in the cPanel Python App.
try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:
    pass

from flask import Flask, render_template, send_from_directory

from .config import Config


def create_app(config: type[Config] = Config, overrides: dict | None = None) -> Flask:
    app = Flask(__name__, static_folder="../static", template_folder="../templates")
    app.config.from_object(config)
    if overrides:
        app.config.update(overrides)

    if not app.config.get("SECRET_KEY"):
        if app.config.get("IS_PRODUCTION"):
            raise RuntimeError("FLASK_SECRET_KEY must be set in production (SECURITY.md §5).")
        # Ephemeral key for local dev/tests only; sessions reset on restart.
        app.config["SECRET_KEY"] = secrets.token_hex(32)

    app.permanent_session_lifetime = timedelta(seconds=app.config["SESSION_LIFETIME_SECONDS"])
    # Attachment blobs are the largest accepted request bodies (plus headroom).
    app.config["MAX_CONTENT_LENGTH"] = app.config["MAX_ATTACHMENT_BYTES"] + 1048576

    from .security import init_security

    init_security(app)

    from .api import bp as api_bp
    from .auth import bp as auth_bp

    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(api_bp, url_prefix="/api")

    # Initialise the schema on first run if the DB path is configured (idempotent).
    if app.config.get("DATABASE_PATH"):
        from .db import init_db

        init_db(app.config["DATABASE_PATH"])

    @app.get("/")
    def index():
        # The demo button is a dev convenience: it needs the flag AND a non-production app,
        # so a stray env var on the live host can never expose it (PLAN.md F-113).
        dev_demo = not app.config.get("IS_PRODUCTION") and bool(app.config.get("DEV_DEMO_BUTTON"))
        return render_template("index.html", dev_demo=dev_demo)

    @app.get("/service-worker.js")
    def service_worker():
        # Served from the root so its scope can control the whole origin.
        resp = send_from_directory(app.static_folder, "service-worker.js")
        resp.headers["Service-Worker-Allowed"] = "/"
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    return app
