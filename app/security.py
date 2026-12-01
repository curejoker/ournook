"""Cross-cutting security: response headers, CSRF, and a small rate limiter.

See SECURITY.md §5 (application security rules) and PLAN.md F-003, F-008. These are
deliberately small and dependency-free so they run on shared cPanel hosting.
"""

import secrets
import time
from collections import deque

from flask import Flask, g, jsonify, request

# Content-Security-Policy. 'wasm-unsafe-eval' is required to compile the libsodium WASM
# module; everything else is first-party only (no CDNs), which keeps the served-code
# trust boundary tight (SECURITY.md §3).
_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'wasm-unsafe-eval'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "manifest-src 'self'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "frame-ancestors 'none'; "
    "form-action 'self'"
)

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class RateLimiter:
    """Fixed-window, in-memory limiter keyed by client IP.

    Adequate for a single Passenger process at household scale. A multi-process or
    multi-host deployment would need a shared store; documented in SECURITY.md.
    """

    def __init__(self, per_minute: int) -> None:
        self.limit = per_minute
        self.window = 60.0
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str, now: float) -> bool:
        hits = self._hits.setdefault(key, deque())
        cutoff = now - self.window
        while hits and hits[0] < cutoff:
            hits.popleft()
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        return True


def _client_ip() -> str:
    # cPanel/Passenger sits behind the web server; trust the nearest proxy hop only.
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote_addr or "unknown"


def init_security(app: Flask) -> None:
    limiter = RateLimiter(app.config["RATELIMIT_AUTH_PER_MINUTE"])
    csrf_cookie = app.config["CSRF_COOKIE_NAME"]
    csrf_header = app.config["CSRF_HEADER_NAME"]

    @app.before_request
    def _csrf_protect():
        # Ensure every visitor has a CSRF token; mint one for this response if absent.
        token = request.cookies.get(csrf_cookie)
        if not token:
            token = secrets.token_urlsafe(32)
            g.new_csrf = token
        g.csrf_token = token

        if request.method not in _SAFE_METHODS and request.path.startswith(("/auth", "/api")):
            sent = request.headers.get(csrf_header, "")
            cookie = request.cookies.get(csrf_cookie, "")
            if not cookie or not sent or not secrets.compare_digest(sent, cookie):
                return jsonify(error="csrf_failed"), 403
        return None

    @app.after_request
    def _headers(resp):
        new_token = g.pop("new_csrf", None)
        if new_token is not None:
            resp.set_cookie(
                csrf_cookie,
                new_token,
                max_age=app.config["SESSION_LIFETIME_SECONDS"],
                secure=app.config["SESSION_COOKIE_SECURE"],
                httponly=False,
                samesite="Lax",
                path="/",
            )
        resp.headers["Content-Security-Policy"] = _CSP
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        if app.config["IS_PRODUCTION"]:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return resp

    def rate_limited() -> bool:
        return not limiter.check(_client_ip(), time.monotonic())

    app.extensions["nook_rate_limited"] = rate_limited
