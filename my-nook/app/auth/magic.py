"""Magic-link login (PLAN.md F-004).

A single-use, short-TTL, browser-bound token emailed to the user. It establishes a *session*
only; the user still supplies a password or passkey to decrypt (ARCHITECTURE.md §3.4). The
token is hashed at rest, so a database leak does not yield a usable link. The email is
content-free (ADR-009).
"""

import secrets
import uuid
from datetime import datetime, timedelta, timezone

from flask import current_app, jsonify, redirect, request

from ..email import send_magic_link
from . import _db, _now_iso, _rate_limited, _sha256_b64u, _start_session, bp, dev_link_enabled

_BIND_COOKIE = "nook_ml_bind"


@bp.post("/magic/request")
def magic_request():
    """Email a sign-in link if the account exists. Always responds generically so the
    response never reveals whether an email is registered (SECURITY.md §5)."""
    if _rate_limited():
        return jsonify(error="rate_limited"), 429
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    if not email or "@" not in email:
        return jsonify(error="invalid_email"), 400

    generic = jsonify(ok=True, message="If that email has an account, a link is on its way.")

    with _db() as conn:
        user = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if user is None:
        return generic  # do not disclose non-existence; do not set a binding cookie

    token = secrets.token_urlsafe(32)
    bind = secrets.token_urlsafe(32)
    ttl = current_app.config["MAGIC_LINK_TTL_SECONDS"]
    expires = (datetime.now(timezone.utc) + timedelta(seconds=ttl)).isoformat()

    with _db() as conn:
        conn.execute(
            "INSERT INTO magic_tokens (id, user_id, token_hash, browser_binding, purpose, "
            "expires_at, used_at) VALUES (?, ?, ?, ?, 'login', ?, NULL)",
            (str(uuid.uuid4()), user["id"], _sha256_b64u(token), _sha256_b64u(bind), expires),
        )

    base = current_app.config.get("APP_BASE_URL") or request.host_url.rstrip("/")
    url = f"{base}/auth/magic/verify?token={token}"
    try:
        send_magic_link(email, url)
    except Exception:
        current_app.logger.exception("magic link send failed")

    resp = generic
    # Bind the link to this browser: the verifier must present the same cookie.
    resp.set_cookie(
        _BIND_COOKIE,
        bind,
        max_age=ttl,
        secure=current_app.config["SESSION_COOKIE_SECURE"],
        httponly=True,
        samesite="Lax",
        path="/auth/magic",
    )
    # Local-dev convenience only: never expose the link in production.
    if dev_link_enabled():
        resp = jsonify(ok=True, dev_link=url)
        resp.set_cookie(
            _BIND_COOKIE,
            bind,
            max_age=ttl,
            secure=False,
            httponly=True,
            samesite="Lax",
            path="/auth/magic",
        )
    return resp


@bp.get("/magic/verify")
def magic_verify():
    """Consume a magic link: single-use, unexpired, and bound to the requesting browser.
    On success, start a session and hand off to the app (which then asks for the unlock
    secret). The token itself is the capability, so this GET needs no CSRF token."""
    token = request.args.get("token", "")
    bind = request.cookies.get(_BIND_COOKIE, "")
    if not token:
        return _fail()

    now = datetime.now(timezone.utc)
    with _db() as conn:
        row = conn.execute(
            "SELECT id, user_id, browser_binding, expires_at, used_at "
            "FROM magic_tokens WHERE token_hash = ? AND purpose = 'login'",
            (_sha256_b64u(token),),
        ).fetchone()
        if row is None or row["used_at"] is not None:
            return _fail()
        if datetime.fromisoformat(row["expires_at"]) < now:
            return _fail()
        if not bind or not secrets.compare_digest(row["browser_binding"], _sha256_b64u(bind)):
            return _fail("This link must be opened in the browser that requested it.")
        conn.execute("UPDATE magic_tokens SET used_at = ? WHERE id = ?", (_now_iso(), row["id"]))
        _start_session(row["user_id"])

    resp = redirect("/")
    resp.delete_cookie(_BIND_COOKIE, path="/auth/magic")
    return resp


def _fail(message: str = "This sign-in link is invalid or has expired."):
    # Keep failures generic and route the user back to the sign-in screen.
    resp = redirect("/?magic=invalid")
    resp.headers["X-Magic-Error"] = message
    return resp
