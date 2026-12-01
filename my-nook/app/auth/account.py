"""Account key management: recovery-key enrolment and password change (PLAN.md F-015,
F-016; ADR-006).

Both are "one key, many unlocks" operations: the random master key never changes, so
content is never re-encrypted. Enrolling recovery adds a wrapped copy; changing the
password replaces the password wrap (and the auth verifier) only. Passkey wraps stay
valid. Everything in these request bodies is ciphertext or KDF metadata.
"""

import json
import uuid

from flask import jsonify, request, session

from . import _db, _hash_auth_key, _now_iso, _too_big, _valid_kdf_params, bp, login_required


@bp.post("/recovery/enrol")
@login_required
def recovery_enrol():
    """Store (or replace) the master key wrapped under the user's recovery key. The
    recovery key itself was generated in the browser and is shown once, never sent."""
    data = request.get_json(silent=True) or {}
    wrapped = data.get("wrapped_master_key")
    nonce = data.get("mk_nonce")
    for value in (wrapped, nonce):
        if not isinstance(value, str) or not value or _too_big(value):
            return jsonify(error="invalid_request"), 400

    with _db() as conn:
        conn.execute(
            "DELETE FROM wrapped_keys WHERE user_id = ? AND method = 'recovery'",
            (session["user_id"],),
        )
        conn.execute(
            "INSERT INTO wrapped_keys (id, user_id, method, credential_id, "
            "wrapped_master_key, wrapped_private_key, wrap_params, created_at) "
            "VALUES (?, ?, 'recovery', NULL, ?, NULL, ?, ?)",
            (
                str(uuid.uuid4()),
                session["user_id"],
                wrapped,
                json.dumps({"mk_nonce": nonce}),
                _now_iso(),
            ),
        )
    return jsonify(ok=True)


@bp.post("/password")
@login_required
def change_password():
    """Replace the password wrap and auth verifier (F-016). Used both for a normal
    password change and to set a new password after a recovery-key unlock. The client
    re-wrapped the same master key under the new password; nothing else changes."""
    data = request.get_json(silent=True) or {}
    fields = (
        "kdf_salt",
        "auth_key",
        "wrapped_master_key",
        "mk_nonce",
        "wrapped_private_key",
        "pk_nonce",
    )
    for field in fields:
        value = data.get(field)
        if not isinstance(value, str) or not value or _too_big(value):
            return jsonify(error="invalid_request"), 400
    kdf_params = data.get("kdf_params")
    if not _valid_kdf_params(kdf_params):
        return jsonify(error="invalid_request"), 400

    wrap_params = json.dumps({"mk_nonce": data["mk_nonce"], "pk_nonce": data["pk_nonce"]})
    with _db() as conn:
        conn.execute(
            "UPDATE users SET auth_hash = ?, kdf_salt = ?, kdf_params = ? WHERE id = ?",
            (
                _hash_auth_key(data["auth_key"]),
                data["kdf_salt"],
                json.dumps(kdf_params),
                session["user_id"],
            ),
        )
        conn.execute(
            "DELETE FROM wrapped_keys WHERE user_id = ? AND method = 'password'",
            (session["user_id"],),
        )
        conn.execute(
            "INSERT INTO wrapped_keys (id, user_id, method, credential_id, "
            "wrapped_master_key, wrapped_private_key, wrap_params, created_at) "
            "VALUES (?, ?, 'password', NULL, ?, ?, ?, ?)",
            (
                str(uuid.uuid4()),
                session["user_id"],
                data["wrapped_master_key"],
                data["wrapped_private_key"],
                wrap_params,
                _now_iso(),
            ),
        )
    return jsonify(ok=True)
