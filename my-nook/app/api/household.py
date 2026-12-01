"""Household sharing: invites, roster, and admission (PLAN.md F-021, F-022, F-023, F-026).

The server brokers membership but never holds the household key in the clear: an invitee
registers with a public key, and an *existing member's client* seals the household key to
that public key (crypto_box_seal). The server stores the sealed copy verbatim (ADR-013).
Invite emails are content-free (ADR-009).
"""

import secrets
import uuid
from datetime import datetime, timedelta, timezone

from flask import current_app, jsonify, request, session

from ..auth import _rate_limited, _sha256_b64u, dev_link_enabled, login_required
from ..email import send_invite
from . import _blob, _db, _now_iso, bp


def _active_membership(conn, user_id: str):
    return conn.execute(
        "SELECT household_id, role, status FROM household_members "
        "WHERE user_id = ? AND status = 'active'",
        (user_id,),
    ).fetchone()


@bp.get("/household/roster")
@login_required
def roster():
    """Members and open invites. Active members only; membership structure (emails, roles)
    is non-secret to the household itself (SECURITY.md §2)."""
    with _db() as conn:
        me = _active_membership(conn, session["user_id"])
        if not me:
            return jsonify(error="not_a_member"), 403
        members = [
            dict(r)
            for r in conn.execute(
                "SELECT hm.user_id, u.email, hm.role, hm.status, hm.joined_at, u.public_key, "
                "(hm.wrapped_household_key IS NOT NULL) AS has_key "
                "FROM household_members hm JOIN users u ON u.id = hm.user_id "
                "WHERE hm.household_id = ? ORDER BY hm.joined_at",
                (me["household_id"],),
            )
        ]
        invites = [
            dict(r)
            for r in conn.execute(
                "SELECT id, email, expires_at, created_at FROM invites "
                "WHERE household_id = ? AND used_at IS NULL AND expires_at > ? "
                "ORDER BY created_at",
                (me["household_id"], _now_iso()),
            )
        ]
    return jsonify(household_id=me["household_id"], members=members, invites=invites)


@bp.post("/household/invite")
@login_required
def invite():
    """Email an invite link. Any active member can invite (ADR-013). The response is
    generic so it cannot be used to probe which emails already have accounts."""
    if _rate_limited():
        return jsonify(error="rate_limited"), 429
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    if not email or "@" not in email or len(email) > 254:
        return jsonify(error="invalid_email"), 400

    with _db() as conn:
        me = _active_membership(conn, session["user_id"])
        if not me:
            return jsonify(error="not_a_member"), 403
        already = conn.execute(
            "SELECT 1 FROM household_members hm JOIN users u ON u.id = hm.user_id "
            "WHERE hm.household_id = ? AND u.email = ?",
            (me["household_id"], email),
        ).fetchone()
        if already:
            return jsonify(ok=True, message="Invite sent.")  # generic; no enumeration

        token = secrets.token_urlsafe(32)
        ttl = current_app.config["INVITE_TTL_SECONDS"]
        expires = (datetime.now(timezone.utc) + timedelta(seconds=ttl)).isoformat()
        conn.execute(
            "INSERT INTO invites (id, household_id, email, token_hash, invited_by, "
            "expires_at, used_at, created_at) VALUES (?, ?, ?, ?, ?, ?, NULL, ?)",
            (
                str(uuid.uuid4()),
                me["household_id"],
                email,
                _sha256_b64u(token),
                session["user_id"],
                expires,
                _now_iso(),
            ),
        )

    base = current_app.config.get("APP_BASE_URL") or request.host_url.rstrip("/")
    url = f"{base}/?invite={token}"
    try:
        send_invite(email, url)
    except Exception:
        current_app.logger.exception("invite send failed")

    if dev_link_enabled():
        return jsonify(ok=True, dev_link=url)
    return jsonify(ok=True, message="Invite sent.")


@bp.delete("/household/invite/<invite_id>")
@login_required
def revoke_invite(invite_id: str):
    with _db() as conn:
        me = _active_membership(conn, session["user_id"])
        if not me:
            return jsonify(error="not_a_member"), 403
        conn.execute(
            "DELETE FROM invites WHERE id = ? AND household_id = ? AND used_at IS NULL",
            (invite_id, me["household_id"]),
        )
    return jsonify(ok=True)


@bp.post("/household/admit")
@login_required
def admit():
    """Attach the sealed household key to a pending member, activating them (F-022).
    The sealing happened on the admitting member's device; the blob is opaque here."""
    data = request.get_json(silent=True) or {}
    target = data.get("user_id")
    sealed = _blob(data, "sealed_household_key")
    if not isinstance(target, str) or sealed is None:
        return jsonify(error="invalid_request"), 400

    with _db() as conn:
        me = _active_membership(conn, session["user_id"])
        if not me:
            return jsonify(error="not_a_member"), 403
        pending = conn.execute(
            "SELECT 1 FROM household_members WHERE household_id = ? AND user_id = ? "
            "AND status = 'pending'",
            (me["household_id"], target),
        ).fetchone()
        if not pending:
            return jsonify(error="not_found"), 404
        conn.execute(
            "UPDATE household_members SET wrapped_household_key = ?, status = 'active' "
            "WHERE household_id = ? AND user_id = ?",
            (sealed, me["household_id"], target),
        )
    return jsonify(ok=True)
