"""Authentication: password bootstrap, magic links, and passkeys (PLAN.md F-001..F-006).

The server only ever sees a *derived auth verifier* or a *public* WebAuthn credential, never
the password and never any key that can decrypt content (ARCHITECTURE.md §3.3). Every key in
a request body is already ciphertext or a public key; the server stores it verbatim.

Routes are split across this package: password flows here, magic links in `magic.py`,
passkeys in `passkey.py`. The submodules are imported at the bottom so they attach to `bp`.
"""

import base64
import hashlib
import hmac
import json
import secrets
import uuid
from datetime import datetime, timezone
from functools import wraps

from flask import Blueprint, current_app, jsonify, request, session

from ..db import session as db_session

bp = Blueprint("auth", __name__)

# Fields the client computes in the browser and the server stores as opaque references.
# sealed_household_key is absent when registering via an invite (the invitee has no
# household key yet; an existing member seals it to them on admission, F-022).
_REGISTER_BLOBS = (
    "kdf_salt",
    "public_key",
    "auth_key",
    "wrapped_master_key",
    "mk_nonce",
    "wrapped_private_key",
    "pk_nonce",
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_b64u(value: str) -> str:
    digest = hashlib.sha256(value.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _hash_auth_key(auth_key: str) -> str:
    """One-way hash of the client's auth verifier, stored in `users.auth_hash`.

    The verifier is already high-entropy (KDF output), so a fast hash is sufficient and a
    database leak does not yield a replayable credential.
    """
    return hashlib.sha256(auth_key.encode("utf-8")).hexdigest()


def _db():
    return db_session(current_app.config["DATABASE_PATH"])


def _too_big(value: str) -> bool:
    return len(value) > current_app.config["MAX_BLOB_BYTES"]


def _rate_limited() -> bool:
    checker = current_app.extensions.get("nook_rate_limited")
    return bool(checker and checker())


def _valid_kdf_params(params) -> bool:
    """Floor the KDF cost (ADR-011): a compromised session must not be able to downgrade
    the stored Argon2id parameters and cheapen offline cracking of a future derivation."""
    if not isinstance(params, dict) or params.get("alg") != "argon2id":
        return False
    try:
        return int(params.get("ops", 0)) >= 2 and int(params.get("mem", 0)) >= 16777216
    except (TypeError, ValueError):
        return False


def dev_link_enabled() -> bool:
    """Dev-only convenience: return tokenized links (magic, invite) in API responses so
    flows are testable without SMTP. Always false in production."""
    return not current_app.config["IS_PRODUCTION"] and bool(
        current_app.config.get("MAGIC_LINK_DEV_RETURN")
    )


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify(error="unauthenticated"), 401
        return view(*args, **kwargs)

    return wrapped


def _start_session(user_id: str) -> None:
    session.clear()
    session["user_id"] = user_id
    session.permanent = True


def _wrap_row(row) -> dict:
    params = json.loads(row["wrap_params"]) if row["wrap_params"] else {}
    return {
        "wrapped_master_key": row["wrapped_master_key"],
        "wrapped_private_key": row["wrapped_private_key"],
        "mk_nonce": params.get("mk_nonce"),
        "pk_nonce": params.get("pk_nonce"),
    }


def _bootstrap_payload(conn, user_id: str) -> dict:
    """The encrypted key bundle a client needs to unlock after login or reload.

    Carries every unlock wrap the user has (password, and one per passkey/PRF credential).
    All values are ciphertext or public; none can decrypt content without the matching
    secret (password or a passkey assertion).
    """
    user = conn.execute(
        "SELECT id, email, kdf_salt, kdf_params, public_key FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    password_wrap = conn.execute(
        "SELECT wrapped_master_key, wrapped_private_key, wrap_params "
        "FROM wrapped_keys WHERE user_id = ? AND method = 'password'",
        (user_id,),
    ).fetchone()
    prf_rows = conn.execute(
        "SELECT wk.credential_id, wk.wrapped_master_key, wk.wrapped_private_key, "
        "wk.wrap_params, wc.prf_salt, wc.device_label "
        "FROM wrapped_keys wk JOIN webauthn_credentials wc "
        "ON wc.credential_id = wk.credential_id "
        "WHERE wk.user_id = ? AND wk.method = 'prf'",
        (user_id,),
    ).fetchall()
    recovery_wrap = conn.execute(
        "SELECT wrapped_master_key, wrapped_private_key, wrap_params "
        "FROM wrapped_keys WHERE user_id = ? AND method = 'recovery'",
        (user_id,),
    ).fetchone()
    member = conn.execute(
        "SELECT household_id, role, status, wrapped_household_key "
        "FROM household_members WHERE user_id = ?",
        (user_id,),
    ).fetchone()

    prf = []
    for row in prf_rows:
        wrap = _wrap_row(row)
        wrap["credential_id"] = row["credential_id"]
        wrap["prf_salt"] = row["prf_salt"]
        wrap["device_label"] = row["device_label"]
        prf.append(wrap)

    return {
        "user": {"id": user["id"], "email": user["email"]},
        "kdf_salt": user["kdf_salt"],
        "kdf_params": json.loads(user["kdf_params"]),
        "public_key": user["public_key"],
        "wraps": {
            "password": _wrap_row(password_wrap) if password_wrap else None,
            "prf": prf,
            "recovery": _wrap_row(recovery_wrap) if recovery_wrap else None,
        },
        "household": (
            {
                "id": member["household_id"],
                "role": member["role"],
                "status": member["status"],
                "sealed_household_key": member["wrapped_household_key"],
            }
            if member
            else None
        ),
    }


@bp.post("/register")
def register():
    if _rate_limited():
        return jsonify(error="rate_limited"), 429
    data = request.get_json(silent=True) or {}

    email = (data.get("email") or "").strip().lower()
    if not email or "@" not in email or len(email) > 254:
        return jsonify(error="invalid_email"), 400

    kdf_params = data.get("kdf_params")
    if not _valid_kdf_params(kdf_params):
        return jsonify(error="invalid_request"), 400
    for field in _REGISTER_BLOBS:
        value = data.get(field)
        if not isinstance(value, str) or not value or _too_big(value):
            return jsonify(error="invalid_request"), 400

    invite_token = data.get("invite_token")
    sealed = data.get("sealed_household_key")
    if invite_token is None:
        # Founding a household requires the household key sealed to the founder.
        if not isinstance(sealed, str) or not sealed or _too_big(sealed):
            return jsonify(error="invalid_request"), 400
    elif not isinstance(invite_token, str) or len(invite_token) > 256:
        return jsonify(error="invalid_request"), 400

    user_id = str(uuid.uuid4())
    now = _now_iso()
    wrap_params = json.dumps({"mk_nonce": data["mk_nonce"], "pk_nonce": data["pk_nonce"]})

    try:
        with _db() as conn:
            invite = None
            if invite_token is not None:
                invite = conn.execute(
                    "SELECT id, household_id, email, expires_at, used_at FROM invites "
                    "WHERE token_hash = ?",
                    (_sha256_b64u(invite_token),),
                ).fetchone()
                if (
                    invite is None
                    or invite["used_at"] is not None
                    or invite["expires_at"] < now
                    or invite["email"] != email
                ):
                    return jsonify(error="invalid_invite"), 400

            conn.execute(
                "INSERT INTO users (id, email, auth_hash, kdf_salt, kdf_params, public_key, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    user_id,
                    email,
                    _hash_auth_key(data["auth_key"]),
                    data["kdf_salt"],
                    json.dumps(kdf_params),
                    data["public_key"],
                    now,
                ),
            )
            conn.execute(
                "INSERT INTO wrapped_keys (id, user_id, method, credential_id, "
                "wrapped_master_key, wrapped_private_key, wrap_params, created_at) "
                "VALUES (?, ?, 'password', NULL, ?, ?, ?, ?)",
                (
                    str(uuid.uuid4()),
                    user_id,
                    data["wrapped_master_key"],
                    data["wrapped_private_key"],
                    wrap_params,
                    now,
                ),
            )
            if invite is not None:
                # Join as a pending member; an active member seals the key on admission.
                conn.execute(
                    "INSERT INTO household_members (household_id, user_id, role, status, "
                    "wrapped_household_key, encrypted_display_name, joined_at) "
                    "VALUES (?, ?, 'member', 'pending', NULL, NULL, ?)",
                    (invite["household_id"], user_id, now),
                )
                conn.execute("UPDATE invites SET used_at = ? WHERE id = ?", (now, invite["id"]))
            else:
                household_id = str(uuid.uuid4())
                conn.execute(
                    "INSERT INTO households (id, created_at) VALUES (?, ?)",
                    (household_id, now),
                )
                conn.execute(
                    "INSERT INTO household_members (household_id, user_id, role, status, "
                    "wrapped_household_key, encrypted_display_name, joined_at) "
                    "VALUES (?, ?, 'owner', 'active', ?, NULL, ?)",
                    (household_id, user_id, sealed, now),
                )
    except Exception:
        # Most likely a duplicate email (UNIQUE). Stay generic to avoid enumeration.
        return jsonify(error="registration_failed"), 409

    _start_session(user_id)
    with _db() as conn:
        return jsonify(_bootstrap_payload(conn, user_id)), 201


@bp.post("/login/challenge")
def login_challenge():
    """Return the KDF salt and params so the client can derive its keys.

    For an unknown email we return a stable decoy salt (HMAC of the email under the server
    secret) so the response does not reveal whether an account exists (SECURITY.md §5).
    """
    if _rate_limited():
        return jsonify(error="rate_limited"), 429
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    if not email or "@" not in email:
        return jsonify(error="invalid_email"), 400

    with _db() as conn:
        row = conn.execute(
            "SELECT kdf_salt, kdf_params FROM users WHERE email = ?", (email,)
        ).fetchone()

    if row is not None:
        return jsonify(kdf_salt=row["kdf_salt"], kdf_params=json.loads(row["kdf_params"]))

    secret = current_app.config["SECRET_KEY"].encode("utf-8")
    decoy = hmac.new(secret, email.encode("utf-8"), hashlib.sha256).digest()
    decoy_salt = base64.urlsafe_b64encode(decoy[:16]).rstrip(b"=").decode("ascii")
    return jsonify(
        kdf_salt=decoy_salt,
        kdf_params={"alg": "argon2id", "ops": 3, "mem": 67108864},
    )


@bp.post("/login")
def login():
    if _rate_limited():
        return jsonify(error="rate_limited"), 429
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    auth_key = data.get("auth_key")
    if not email or not isinstance(auth_key, str) or not auth_key or _too_big(auth_key):
        return jsonify(error="invalid_request"), 400

    with _db() as conn:
        row = conn.execute("SELECT id, auth_hash FROM users WHERE email = ?", (email,)).fetchone()
        # Always run the comparison to keep timing roughly uniform for unknown emails.
        expected = row["auth_hash"] if row else secrets.token_hex(32)
        ok = hmac.compare_digest(expected, _hash_auth_key(auth_key))
        if not row or not ok:
            return jsonify(error="login_failed"), 401
        _start_session(row["id"])
        return jsonify(_bootstrap_payload(conn, row["id"]))


@bp.post("/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


# Attach the magic-link, passkey, and account routes to `bp` (imported last; avoids a cycle).
from . import account, magic, passkey  # noqa: E402,F401
