"""Server-contract tests for Phase 4 account management and comments (PLAN.md F-009, F-015,
F-016, F-096).

Covers:
- POST /auth/recovery/enrol          (F-015)
- POST /auth/password                (F-016)
- GET  /auth/passkey/list            (F-009)
- DELETE /auth/passkey/<id>          (F-009)
- POST /api/comments                 (F-096)
- DELETE /api/comments/<id>          (F-096)
- GET  /api/sync  now returns "comments" key (F-096)
"""

import base64

from conftest import ApiClient, register_payload

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).rstrip(b"=").decode()


def _register(api, email: str):
    """Register and return the bootstrap payload."""
    resp = api.post("/auth/register", register_payload(email))
    assert resp.status_code == 201
    return resp.get_json()


def _login(api, email: str, auth_key: str):
    """Full challenge + login, returns the response."""
    api.post("/auth/login/challenge", {"email": email})
    return api.post("/auth/login", {"email": email, "auth_key": auth_key})


def _make_list_and_item(api):
    """Create one list and one item; return (list_id, item_id)."""
    blob = _b64("OPAQUE-META")
    r = api.post("/api/lists", {"encrypted_meta": blob, "nonce": _b64("nonce-list")})
    assert r.status_code == 201
    list_id = r.get_json()["id"]
    r = api.post(
        "/api/items",
        {"list_id": list_id, "encrypted_payload": _b64("OPAQUE-ITEM"), "nonce": _b64("nonce-item")},
    )
    assert r.status_code == 201
    return list_id, r.get_json()["id"]


# ---------------------------------------------------------------------------
# POST /auth/recovery/enrol
# ---------------------------------------------------------------------------


def test_recovery_enrol_200(api):
    _register(api, "recovery-enrol@example.com")
    resp = api.post(
        "/auth/recovery/enrol",
        {"wrapped_master_key": _b64("REC-MK"), "mk_nonce": _b64("rec-nonce")},
    )
    assert resp.status_code == 200
    assert resp.get_json()["ok"] is True


def test_recovery_enrol_replaces_existing(api):
    """Enrolling twice must keep only the most-recent recovery wrap."""
    _register(api, "recovery-replace@example.com")
    api.post(
        "/auth/recovery/enrol",
        {"wrapped_master_key": _b64("REC-MK-V1"), "mk_nonce": _b64("rec-nonce-v1")},
    )
    api.post(
        "/auth/recovery/enrol",
        {"wrapped_master_key": _b64("REC-MK-V2"), "mk_nonce": _b64("rec-nonce-v2")},
    )
    boot = api.get("/api/bootstrap").get_json()
    recovery = boot["wraps"]["recovery"]
    assert recovery is not None
    assert recovery["wrapped_master_key"] == _b64("REC-MK-V2")


def test_recovery_enrol_bootstrap_shows_all_wrap_methods(api):
    """After enrolment, bootstrap wraps must include password, prf, and recovery keys."""
    _register(api, "recovery-bootstrap@example.com")
    api.post(
        "/auth/recovery/enrol",
        {"wrapped_master_key": _b64("REC-MK"), "mk_nonce": _b64("rec-nonce")},
    )
    boot = api.get("/api/bootstrap").get_json()
    wraps = boot["wraps"]
    assert "password" in wraps
    assert "prf" in wraps
    assert "recovery" in wraps
    assert wraps["recovery"]["wrapped_master_key"] == _b64("REC-MK")


def test_recovery_enrol_400_missing_fields(api):
    _register(api, "recovery-bad@example.com")
    # missing mk_nonce
    resp = api.post("/auth/recovery/enrol", {"wrapped_master_key": _b64("REC-MK")})
    assert resp.status_code == 400
    # missing both
    resp = api.post("/auth/recovery/enrol", {})
    assert resp.status_code == 400


def test_recovery_enrol_401_unauthenticated(api):
    # No session established.
    resp = api.post(
        "/auth/recovery/enrol",
        {"wrapped_master_key": _b64("REC-MK"), "mk_nonce": _b64("rec-nonce")},
    )
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# POST /auth/password (change password)
# ---------------------------------------------------------------------------


def _change_password_payload(new_auth_key: str) -> dict:
    return {
        "kdf_salt": _b64("new-kdf-salt"),
        "kdf_params": {"alg": "argon2id", "ops": 3, "mem": 67108864},
        "auth_key": new_auth_key,
        "wrapped_master_key": _b64("NEW-WRAPPED-MK"),
        "mk_nonce": _b64("new-mk-nonce"),
        "wrapped_private_key": _b64("NEW-WRAPPED-PK"),
        "pk_nonce": _b64("new-pk-nonce"),
    }


def test_password_change_200(api):
    email = "pw-change-ok@example.com"
    _register(api, email)
    resp = api.post("/auth/password", _change_password_payload(_b64("new-auth-key-ok")))
    assert resp.status_code == 200
    assert resp.get_json().get("ok") is True


def test_password_change_old_key_rejected(api):
    """After a password change, the old auth_key must no longer log in."""
    email = "pw-change-old@example.com"
    _register(api, email)
    old_auth_key = _b64("authkey-" + email)
    new_auth_key = _b64("brand-new-auth-key-old")
    api.post("/auth/password", _change_password_payload(new_auth_key))
    api.post("/auth/logout", {})
    resp = _login(api, email, old_auth_key)
    assert resp.status_code == 401


def test_password_change_new_key_accepted(api):
    """After a password change, the new auth_key must log in successfully."""
    email = "pw-change-new@example.com"
    _register(api, email)
    new_auth_key = _b64("brand-new-auth-key-new")
    api.post("/auth/password", _change_password_payload(new_auth_key))
    api.post("/auth/logout", {})
    resp = _login(api, email, new_auth_key)
    assert resp.status_code == 200
    assert resp.get_json()["household"]["role"] == "owner"


def test_password_change_bootstrap_wraps_reflect_new_key(api):
    """Bootstrap wraps.password.wrapped_master_key must equal the value just submitted."""
    email = "pw-change-wrap@example.com"
    _register(api, email)
    new_auth_key = _b64("brand-new-auth-key-wrap")
    payload = _change_password_payload(new_auth_key)
    api.post("/auth/password", payload)
    api.post("/auth/logout", {})
    login_resp = _login(api, email, new_auth_key)
    assert login_resp.status_code == 200
    boot = login_resp.get_json()
    assert boot["wraps"]["password"]["wrapped_master_key"] == payload["wrapped_master_key"]


def test_password_change_400_kdf_params_not_dict(api):
    """kdf_params must be a dict; a string should be rejected with 400."""
    email = "pw-change-type@example.com"
    _register(api, email)
    bad_payload = _change_password_payload(_b64("some-new-key"))
    bad_payload["kdf_params"] = "not-a-dict"
    resp = api.post("/auth/password", bad_payload)
    assert resp.status_code == 400


def test_password_change_400_missing_field(api):
    """Any missing required field must yield 400."""
    email = "pw-change-missing@example.com"
    _register(api, email)
    payload = _change_password_payload(_b64("new-key-missing"))
    del payload["kdf_salt"]
    resp = api.post("/auth/password", payload)
    assert resp.status_code == 400


def test_password_change_401_unauthenticated(api):
    resp = api.post("/auth/password", _change_password_payload(_b64("new-key-unauth")))
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# GET /auth/passkey/list  and  DELETE /auth/passkey/<credential_id>
# ---------------------------------------------------------------------------


def test_passkey_list_empty_for_new_user(api):
    """A freshly registered user has no passkeys (no WebAuthn ceremony in tests)."""
    _register(api, "pk-list@example.com")
    resp = api.get("/auth/passkey/list")
    assert resp.status_code == 200
    body = resp.get_json()
    assert "passkeys" in body
    assert body["passkeys"] == []


def test_passkey_list_401_unauthenticated(api):
    resp = api.get("/auth/passkey/list")
    assert resp.status_code == 401


def test_passkey_delete_404_unknown_credential(api):
    """Deleting a credential that does not exist returns 404."""
    _register(api, "pk-delete@example.com")
    resp = api.delete("/auth/passkey/whatever")
    assert resp.status_code == 404


def test_passkey_delete_401_unauthenticated(api):
    resp = api.delete("/auth/passkey/some-cred-id")
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# POST /api/comments
# ---------------------------------------------------------------------------


def test_comment_create_201(api):
    _register(api, "cmt-create@example.com")
    _, item_id = _make_list_and_item(api)
    resp = api.post(
        "/api/comments",
        {
            "item_id": item_id,
            "encrypted_payload": _b64("COMMENT-BLOB"),
            "nonce": _b64("cmt-nonce"),
        },
    )
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["item_id"] == item_id
    assert "id" in body
    assert "updated_at" in body


def test_comment_create_idempotent(api):
    """Posting the same comment id twice must return 200 on the second call."""
    _register(api, "cmt-idem@example.com")
    _, item_id = _make_list_and_item(api)
    comment_id = "fixed-comment-id-idem"
    first = api.post(
        "/api/comments",
        {
            "id": comment_id,
            "item_id": item_id,
            "encrypted_payload": _b64("COMMENT-BLOB"),
            "nonce": _b64("cmt-nonce"),
        },
    )
    assert first.status_code == 201
    second = api.post(
        "/api/comments",
        {
            "id": comment_id,
            "item_id": item_id,
            "encrypted_payload": _b64("COMMENT-BLOB-2"),
            "nonce": _b64("cmt-nonce-2"),
        },
    )
    assert second.status_code == 200
    assert second.get_json()["id"] == comment_id


def test_comment_create_404_item_in_other_household(app):
    """A user must not be able to comment on an item in another household."""
    alice_client = ApiClient(app.test_client())
    bob_client = ApiClient(app.test_client())
    _register(alice_client, "cmt-alice@example.com")
    _register(bob_client, "cmt-bob@example.com")

    _, item_id = _make_list_and_item(alice_client)

    resp = bob_client.post(
        "/api/comments",
        {
            "item_id": item_id,
            "encrypted_payload": _b64("BOB-COMMENT"),
            "nonce": _b64("cmt-nonce"),
        },
    )
    assert resp.status_code == 404


def test_comment_create_400_missing_fields(api):
    _register(api, "cmt-bad@example.com")
    _, item_id = _make_list_and_item(api)
    # missing encrypted_payload
    resp = api.post("/api/comments", {"item_id": item_id, "nonce": _b64("n")})
    assert resp.status_code == 400


def test_comment_create_401_unauthenticated(api):
    resp = api.post(
        "/api/comments",
        {"item_id": "x", "encrypted_payload": _b64("X"), "nonce": _b64("n")},
    )
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# GET /api/sync includes comments
# ---------------------------------------------------------------------------


def test_sync_includes_comments_key(api):
    _register(api, "sync-cmt@example.com")
    data = api.get("/api/sync").get_json()
    assert "comments" in data


def test_sync_returns_comment_blob_verbatim(api):
    _register(api, "sync-cmt-blob@example.com")
    _, item_id = _make_list_and_item(api)
    comment_blob = _b64("COMMENT-BLOB-VERBATIM")
    r = api.post(
        "/api/comments",
        {"item_id": item_id, "encrypted_payload": comment_blob, "nonce": _b64("nonce")},
    )
    assert r.status_code == 201
    comment_id = r.get_json()["id"]

    data = api.get("/api/sync").get_json()
    matching = [c for c in data["comments"] if c["id"] == comment_id]
    assert len(matching) == 1
    assert matching[0]["encrypted_payload"] == comment_blob
    assert matching[0]["item_id"] == item_id


# ---------------------------------------------------------------------------
# DELETE /api/comments/<id>
# ---------------------------------------------------------------------------


def test_comment_delete_soft_deletes(api):
    """Deleting a comment soft-deletes it; sync must reflect a non-null deleted_at."""
    _register(api, "cmt-del@example.com")
    _, item_id = _make_list_and_item(api)
    r = api.post(
        "/api/comments",
        {"item_id": item_id, "encrypted_payload": _b64("TO-DELETE"), "nonce": _b64("nd")},
    )
    comment_id = r.get_json()["id"]
    del_resp = api.delete(f"/api/comments/{comment_id}")
    assert del_resp.status_code == 200
    body = del_resp.get_json()
    assert body["id"] == comment_id
    assert body["deleted_at"] is not None

    sync = api.get("/api/sync").get_json()
    row = next((c for c in sync["comments"] if c["id"] == comment_id), None)
    assert row is not None
    assert row["deleted_at"] is not None


def test_comment_delete_404_other_household(app):
    """Deleting a comment in another household must return 404."""
    alice_client = ApiClient(app.test_client())
    bob_client = ApiClient(app.test_client())
    _register(alice_client, "cmt-del-alice@example.com")
    _register(bob_client, "cmt-del-bob@example.com")

    _, item_id = _make_list_and_item(alice_client)
    r = alice_client.post(
        "/api/comments",
        {"item_id": item_id, "encrypted_payload": _b64("ALICE-COMMENT"), "nonce": _b64("na")},
    )
    comment_id = r.get_json()["id"]

    resp = bob_client.delete(f"/api/comments/{comment_id}")
    assert resp.status_code == 404


def test_comment_delete_404_unknown(api):
    _register(api, "cmt-del-unknown@example.com")
    resp = api.delete("/api/comments/does-not-exist")
    assert resp.status_code == 404


def test_comment_delete_401_unauthenticated(api):
    resp = api.delete("/api/comments/some-id")
    assert resp.status_code == 401
