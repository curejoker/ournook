"""Household-sharing endpoint tests (PLAN.md F-021, F-022, F-026).

Covers: invite creation, invite-based registration, roster, admission, revocation, and
the various rejection paths. All content fields are opaque blobs; real crypto round-trips
are in tests/crypto_roundtrip.mjs (CLAUDE.md §4.3).
"""

import sqlite3
from urllib.parse import parse_qs, urlsplit

from conftest import ApiClient, register_payload

# ---------- helpers ----------


def _invite_token(resp) -> str:
    """Extract the invite token from a dev_link response."""
    dev_link = resp.get_json()["dev_link"]
    qs = parse_qs(urlsplit(dev_link).query)
    return qs["invite"][0]


def _register_with_invite(app, email: str, token: str) -> ApiClient:
    """Register a new user via an invite token and return their ApiClient."""
    client = ApiClient(app.test_client())
    payload = register_payload(email)
    del payload["sealed_household_key"]
    payload["invite_token"] = token
    resp = client.post("/auth/register", payload)
    assert resp.status_code == 201, resp.get_json()
    return client


# ---------- test 1: full happy path ----------


def test_full_invite_and_admit_flow(app):
    """Owner invites bob, bob registers pending, owner admits bob, bob becomes active."""
    owner = ApiClient(app.test_client())
    owner.post("/auth/register", register_payload("owner@example.com"))

    # Owner invites bob.
    invite_resp = owner.post("/api/household/invite", {"email": "bob@example.com"})
    assert invite_resp.status_code == 200
    token = _invite_token(invite_resp)

    # Bob registers with the invite token; no sealed_household_key.
    bob = _register_with_invite(app, "bob@example.com", token)
    bob_bootstrap = bob.get("/api/bootstrap").get_json()
    hh = bob_bootstrap["household"]
    assert hh["status"] == "pending"
    assert hh["sealed_household_key"] is None

    # Owner's roster shows bob as pending with a public key but no household key.
    roster = owner.get("/api/household/roster").get_json()
    bob_row = next(m for m in roster["members"] if m["email"] == "bob@example.com")
    assert bob_row["status"] == "pending"
    assert bob_row["public_key"]
    assert not bob_row["has_key"]

    # Owner admits bob, passing an opaque sealed blob.
    sealed_blob = "c2VhbGVkLWtleS1ibG9i"  # base64-ish opaque string
    admit_resp = owner.post(
        "/api/household/admit",
        {"user_id": bob_row["user_id"], "sealed_household_key": sealed_blob},
    )
    assert admit_resp.status_code == 200
    assert admit_resp.get_json()["ok"] is True

    # Bob's bootstrap now shows active status and the sealed blob.
    bob_bootstrap2 = bob.get("/api/bootstrap").get_json()
    hh2 = bob_bootstrap2["household"]
    assert hh2["status"] == "active"
    assert hh2["sealed_household_key"] == sealed_blob

    # Roster reflects the change.
    roster2 = owner.get("/api/household/roster").get_json()
    bob_row2 = next(m for m in roster2["members"] if m["email"] == "bob@example.com")
    assert bob_row2["has_key"]


# ---------- test 2: invite token is bound to the invited email ----------


def test_invite_token_bound_to_email(app):
    """Registering with an invite token but a different email returns 400 invalid_invite."""
    owner = ApiClient(app.test_client())
    owner.post("/auth/register", register_payload("owner2@example.com"))

    token = _invite_token(owner.post("/api/household/invite", {"email": "intended@example.com"}))

    # A different email with the same token should be rejected.
    wrong = ApiClient(app.test_client())
    payload = register_payload("wrong@example.com")
    del payload["sealed_household_key"]
    payload["invite_token"] = token
    resp = wrong.post("/auth/register", payload)
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "invalid_invite"


# ---------- test 3: invite token is single-use ----------


def test_invite_token_single_use(app):
    """After the intended user registers, the same token is rejected for a third email."""
    owner = ApiClient(app.test_client())
    owner.post("/auth/register", register_payload("owner3@example.com"))

    token = _invite_token(owner.post("/api/household/invite", {"email": "once@example.com"}))

    # Intended user registers successfully.
    _register_with_invite(app, "once@example.com", token)

    # A third user tries to reuse the same token.
    third = ApiClient(app.test_client())
    payload = register_payload("third@example.com")
    del payload["sealed_household_key"]
    payload["invite_token"] = token
    resp = third.post("/auth/register", payload)
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "invalid_invite"


# ---------- test 4: expired invite is rejected ----------


def test_expired_invite_rejected(app):
    """An invite whose expires_at is in the past is rejected at registration time."""
    owner = ApiClient(app.test_client())
    owner.post("/auth/register", register_payload("owner4@example.com"))

    token = _invite_token(owner.post("/api/household/invite", {"email": "expired@example.com"}))

    # Backdate the invite directly in the DB.
    db_path = app.config["DATABASE_PATH"]
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "UPDATE invites SET expires_at = '2000-01-01T00:00:00+00:00' WHERE used_at IS NULL"
        )

    late = ApiClient(app.test_client())
    payload = register_payload("expired@example.com")
    del payload["sealed_household_key"]
    payload["invite_token"] = token
    resp = late.post("/auth/register", payload)
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "invalid_invite"


# ---------- test 5: roster / invite / admit require active membership ----------


def test_membership_required_for_household_endpoints(app):
    """Unauthenticated requests get 401; pending members get 403."""
    owner = ApiClient(app.test_client())
    owner.post("/auth/register", register_payload("owner5@example.com"))

    token = _invite_token(owner.post("/api/household/invite", {"email": "pending5@example.com"}))
    bob = _register_with_invite(app, "pending5@example.com", token)

    # An unauthenticated client receives 401 on roster (login_required fires first).
    anon = ApiClient(app.test_client())
    assert anon.get("/api/household/roster").status_code == 401

    # A pending member gets 403 on roster and 403 on invite.
    assert bob.get("/api/household/roster").status_code == 403
    assert bob.post("/api/household/invite", {"email": "another@example.com"}).status_code == 403


# ---------- test 6: admit validates target is actually pending ----------


def test_admit_unknown_user_returns_404(app):
    """Admitting a user_id that is not pending in the owner's household returns 404."""
    owner = ApiClient(app.test_client())
    owner.post("/auth/register", register_payload("owner6@example.com"))

    resp = owner.post(
        "/api/household/admit",
        {"user_id": "00000000-0000-0000-0000-000000000000", "sealed_household_key": "blob"},
    )
    assert resp.status_code == 404
    assert resp.get_json()["error"] == "not_found"


# ---------- test 7: revoke invite ----------


def test_revoke_invite(app):
    """Owner creates an invite, sees it in roster, revokes it, roster invites are empty."""
    owner = ApiClient(app.test_client())
    owner.post("/auth/register", register_payload("owner7@example.com"))

    owner.post("/api/household/invite", {"email": "revoked@example.com"})

    roster_before = owner.get("/api/household/roster").get_json()
    assert len(roster_before["invites"]) == 1
    invite_id = roster_before["invites"][0]["id"]

    del_resp = owner.delete(f"/api/household/invite/{invite_id}")
    assert del_resp.status_code == 200
    assert del_resp.get_json()["ok"] is True

    roster_after = owner.get("/api/household/roster").get_json()
    assert roster_after["invites"] == []


# ---------- test 8: inviting an existing member returns 200 without a dev_link ----------


def test_inviting_existing_member_is_generic(app):
    """Inviting an email already in the household returns 200 ok but no dev_link."""
    owner = ApiClient(app.test_client())
    reg = owner.post("/auth/register", register_payload("owner8@example.com"))
    assert reg.status_code == 201

    resp = owner.post("/api/household/invite", {"email": "owner8@example.com"})
    assert resp.status_code == 200
    body = resp.get_json()
    assert body.get("ok") is True
    assert "dev_link" not in body

    # No new invite row was created.
    roster = owner.get("/api/household/roster").get_json()
    assert roster["invites"] == []


def test_pending_member_cannot_touch_content(app):
    """The admission gate is server-enforced: a pending member may not read or write
    household content rows, even though everything is ciphertext (review fix)."""
    import base64

    owner = ApiClient(app.test_client())
    owner.post("/auth/register", register_payload("gatekeeper@example.com"))
    token = _invite_token(owner.post("/api/household/invite", {"email": "lurker@example.com"}))
    lurker = _register_with_invite(app, "lurker@example.com", token)

    blob = base64.urlsafe_b64encode(b"OPAQUE").rstrip(b"=").decode()
    owner_list = owner.post("/api/lists", {"encrypted_meta": blob, "nonce": "bm9uY2U"}).get_json()

    assert lurker.get("/api/sync").status_code == 404
    assert (
        lurker.post("/api/lists", {"encrypted_meta": blob, "nonce": "bm9uY2U"}).status_code == 404
    )
    assert lurker.delete(f"/api/lists/{owner_list['id']}").status_code == 404

    # After admission the same member has normal access.
    roster = owner.get("/api/household/roster").get_json()
    pending = [m for m in roster["members"] if m["status"] == "pending"][0]
    owner.post(
        "/api/household/admit",
        {"user_id": pending["user_id"], "sealed_household_key": "U0VBTEVE"},
    )
    assert lurker.get("/api/sync").status_code == 200
