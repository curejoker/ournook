"""Passkeys: WebAuthn registration and assertion, plus the PRF-wrapped key bundle
(PLAN.md F-005, F-006, F-014; ADR-005, ADR-006).

The server verifies the ceremony (py_webauthn) and stores only *public* credential data plus
a non-secret per-credential PRF salt. The PRF secret itself is produced by the authenticator
in the browser and never reaches the server; the client uses it to wrap/unwrap the master key
(see static/js/crypto.js). One assertion both logs the user in and yields the secret that
decrypts, so a trusted device needs no password day to day.
"""

import json
import secrets
import uuid

from flask import current_app, jsonify, request, session
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url, options_to_json
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from . import _bootstrap_payload, _db, _now_iso, _rate_limited, _start_session, bp, login_required


def _rp():
    """Return (rp_id, rp_name, origin) or None if passkeys are not configured."""
    cfg = current_app.config
    rp_id = cfg.get("WEBAUTHN_RP_ID")
    origin = cfg.get("WEBAUTHN_ORIGIN")
    if not rp_id or not origin:
        return None
    return rp_id, cfg.get("WEBAUTHN_RP_NAME") or "Nook", origin


def _unavailable():
    return jsonify(error="passkeys_unavailable"), 503


def _too_big(value: str) -> bool:
    return (
        not isinstance(value, str) or not value or len(value) > current_app.config["MAX_BLOB_BYTES"]
    )


@bp.post("/passkey/register/options")
def register_options():
    if not session.get("user_id"):
        return jsonify(error="unauthenticated"), 401
    rp = _rp()
    if not rp:
        return _unavailable()
    rp_id, rp_name, _ = rp

    with _db() as conn:
        user = conn.execute(
            "SELECT id, email FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()
        existing = conn.execute(
            "SELECT credential_id FROM webauthn_credentials WHERE user_id = ?",
            (user["id"],),
        ).fetchall()

    options = generate_registration_options(
        rp_id=rp_id,
        rp_name=rp_name,
        user_name=user["email"],
        user_id=uuid.UUID(user["id"]).bytes,
        user_display_name=user["email"],
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
        exclude_credentials=[
            PublicKeyCredentialDescriptor(id=base64url_to_bytes(r["credential_id"]))
            for r in existing
        ],
    )
    session["pk_reg_chal"] = bytes_to_base64url(options.challenge)
    # The client adds the `prf` extension to these options before calling create().
    return jsonify(options=json.loads(options_to_json(options)))


@bp.post("/passkey/register/verify")
def register_verify():
    if not session.get("user_id"):
        return jsonify(error="unauthenticated"), 401
    rp = _rp()
    if not rp:
        return _unavailable()
    rp_id, _, origin = rp
    challenge = session.pop("pk_reg_chal", None)
    if not challenge:
        return jsonify(error="no_challenge"), 400

    data = request.get_json(silent=True) or {}
    credential = data.get("credential")
    label = (data.get("label") or "")[:64] or None
    if not credential:
        return jsonify(error="invalid_request"), 400

    try:
        result = verify_registration_response(
            credential=credential,
            expected_challenge=base64url_to_bytes(challenge),
            expected_rp_id=rp_id,
            expected_origin=origin,
            require_user_verification=True,
        )
    except Exception:
        return jsonify(error="verification_failed"), 400

    credential_id = bytes_to_base64url(result.credential_id)
    prf_salt = bytes_to_base64url(secrets.token_bytes(32))
    transports = json.dumps(credential.get("response", {}).get("transports", []))
    with _db() as conn:
        conn.execute(
            "INSERT INTO webauthn_credentials (id, user_id, credential_id, public_key, "
            "sign_count, transports, prf_salt, device_label, created_at, last_used_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)",
            (
                str(uuid.uuid4()),
                session["user_id"],
                credential_id,
                bytes_to_base64url(result.credential_public_key),
                result.sign_count,
                transports,
                prf_salt,
                label,
                _now_iso(),
            ),
        )
    # The client now runs one PRF assertion with this salt and posts the wrapped keys.
    return jsonify(credential_id=credential_id, prf_salt=prf_salt)


@bp.post("/passkey/wrap")
def passkey_wrap():
    """Store the master/private keys wrapped under this credential's PRF-derived key
    (F-014). These are ciphertext to the server, openable only with a passkey assertion."""
    if not session.get("user_id"):
        return jsonify(error="unauthenticated"), 401
    data = request.get_json(silent=True) or {}
    credential_id = data.get("credential_id")
    # Only the master key is re-wrapped under PRF; the private key stays canonically wrapped
    # under the master key (recovered via the password wrap on unlock).
    if (
        not isinstance(credential_id, str)
        or _too_big(data.get("wrapped_master_key"))
        or _too_big(data.get("mk_nonce"))
    ):
        return jsonify(error="invalid_request"), 400

    with _db() as conn:
        owned = conn.execute(
            "SELECT 1 FROM webauthn_credentials WHERE credential_id = ? AND user_id = ?",
            (credential_id, session["user_id"]),
        ).fetchone()
        if not owned:
            return jsonify(error="not_found"), 404
        # Replace any prior PRF wrap for this credential (re-enrol is idempotent).
        conn.execute(
            "DELETE FROM wrapped_keys WHERE credential_id = ? AND method = 'prf'",
            (credential_id,),
        )
        conn.execute(
            "INSERT INTO wrapped_keys (id, user_id, method, credential_id, "
            "wrapped_master_key, wrapped_private_key, wrap_params, created_at) "
            "VALUES (?, ?, 'prf', ?, ?, NULL, ?, ?)",
            (
                str(uuid.uuid4()),
                session["user_id"],
                credential_id,
                data["wrapped_master_key"],
                json.dumps({"mk_nonce": data["mk_nonce"]}),
                _now_iso(),
            ),
        )
    return jsonify(ok=True)


@bp.post("/passkey/login/options")
def login_options():
    if _rate_limited():
        return jsonify(error="rate_limited"), 429
    rp = _rp()
    if not rp:
        return _unavailable()
    rp_id, _, _ = rp
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()

    creds = []
    if email and "@" in email:
        with _db() as conn:
            creds = conn.execute(
                "SELECT wc.credential_id, wc.prf_salt FROM webauthn_credentials wc "
                "JOIN users u ON u.id = wc.user_id WHERE u.email = ?",
                (email,),
            ).fetchall()

    options = generate_authentication_options(
        rp_id=rp_id,
        allow_credentials=[
            PublicKeyCredentialDescriptor(id=base64url_to_bytes(c["credential_id"])) for c in creds
        ],
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    session["pk_login_chal"] = bytes_to_base64url(options.challenge)
    # Map each credential to its PRF salt so the client can request prf.evalByCredential.
    prf = {c["credential_id"]: c["prf_salt"] for c in creds}
    return jsonify(options=json.loads(options_to_json(options)), prf=prf)


@bp.post("/passkey/login/verify")
def login_verify():
    rp = _rp()
    if not rp:
        return _unavailable()
    rp_id, _, origin = rp
    challenge = session.pop("pk_login_chal", None)
    if not challenge:
        return jsonify(error="no_challenge"), 400
    data = request.get_json(silent=True) or {}
    credential = data.get("credential")
    if not credential or not credential.get("id"):
        return jsonify(error="invalid_request"), 400

    with _db() as conn:
        row = conn.execute(
            "SELECT user_id, public_key, sign_count FROM webauthn_credentials "
            "WHERE credential_id = ?",
            (credential["id"],),
        ).fetchone()
        if row is None:
            return jsonify(error="login_failed"), 401
        try:
            result = verify_authentication_response(
                credential=credential,
                expected_challenge=base64url_to_bytes(challenge),
                expected_rp_id=rp_id,
                expected_origin=origin,
                credential_public_key=base64url_to_bytes(row["public_key"]),
                credential_current_sign_count=row["sign_count"],
                require_user_verification=True,
            )
        except Exception:
            return jsonify(error="login_failed"), 401

        conn.execute(
            "UPDATE webauthn_credentials SET sign_count = ?, last_used_at = ? "
            "WHERE credential_id = ?",
            (result.new_sign_count, _now_iso(), credential["id"]),
        )
        _start_session(row["user_id"])
        return jsonify(_bootstrap_payload(conn, row["user_id"]))


@bp.get("/passkey/list")
@login_required
def list_passkeys():
    """Device management (F-009): the user's enrolled passkeys. Labels and timestamps are
    non-sensitive metadata; sessions are stateless signed cookies so only credentials can
    be listed and revoked here."""
    with _db() as conn:
        rows = conn.execute(
            "SELECT credential_id, device_label, created_at, last_used_at "
            "FROM webauthn_credentials WHERE user_id = ? ORDER BY created_at",
            (session["user_id"],),
        ).fetchall()
    return jsonify(passkeys=[dict(r) for r in rows])


@bp.delete("/passkey/<path:credential_id>")
@login_required
def remove_passkey(credential_id: str):
    """Revoke a passkey: drop the credential and its PRF wrap. The master key is untouched
    (ADR-006), so other unlock methods keep working."""
    with _db() as conn:
        owned = conn.execute(
            "SELECT 1 FROM webauthn_credentials WHERE credential_id = ? AND user_id = ?",
            (credential_id, session["user_id"]),
        ).fetchone()
        if not owned:
            return jsonify(error="not_found"), 404
        conn.execute(
            "DELETE FROM wrapped_keys WHERE credential_id = ? AND user_id = ? "
            "AND method = 'prf'",
            (credential_id, session["user_id"]),
        )
        conn.execute(
            "DELETE FROM webauthn_credentials WHERE credential_id = ? AND user_id = ?",
            (credential_id, session["user_id"]),
        )
    return jsonify(ok=True)
