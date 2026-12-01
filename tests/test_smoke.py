"""Server-contract tests (PLAN.md F-001..F-003, F-030, F-031, F-040).

These verify the *server* half of the guarantee: it stores and returns opaque blobs,
enforces auth/CSRF/scoping, and never holds decrypted content. The browser crypto
round-trips live in tests/crypto_roundtrip.mjs.
"""

import base64
import sqlite3

from conftest import register_payload


def test_healthz(client):
    assert client.get("/healthz").get_json() == {"status": "ok"}


def test_register_returns_bundle_and_creates_household(api):
    resp = api.post("/auth/register", register_payload("ada@example.com"))
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["user"]["email"] == "ada@example.com"
    assert body["household"]["role"] == "owner"
    assert body["household"]["sealed_household_key"]
    # Bootstrap returns the same key bundle for the live session.
    boot = api.get("/api/bootstrap").get_json()
    assert boot["user"]["email"] == "ada@example.com"


def test_csrf_required_on_writes(client):
    client.get("/healthz")  # mint the cookie but do not echo it in the header
    resp = client.post("/auth/register", json=register_payload("no-csrf@example.com"))
    assert resp.status_code == 403
    assert resp.get_json()["error"] == "csrf_failed"


def test_duplicate_email_is_generic(api):
    api.post("/auth/register", register_payload("dup@example.com"))
    resp = api.post("/auth/register", register_payload("dup@example.com"))
    assert resp.status_code == 409
    assert resp.get_json()["error"] == "registration_failed"


def test_login_flow(api):
    email = "grace@example.com"
    api.post("/auth/register", register_payload(email))
    api.post("/auth/logout", {})

    challenge = api.post("/auth/login/challenge", {"email": email})
    assert challenge.status_code == 200
    assert "kdf_salt" in challenge.get_json()

    # auth_key matches what register_payload derived for this email.
    good = base64.urlsafe_b64encode(("authkey-" + email).encode()).rstrip(b"=").decode()
    ok = api.post("/auth/login", {"email": email, "auth_key": good})
    assert ok.status_code == 200
    assert ok.get_json()["household"]["role"] == "owner"

    api.post("/auth/logout", {})
    bad = api.post("/auth/login", {"email": email, "auth_key": good + "x"})
    assert bad.status_code == 401


def test_login_unknown_email_does_not_enumerate(api):
    challenge = api.post("/auth/login/challenge", {"email": "ghost@example.com"})
    assert challenge.status_code == 200  # a decoy salt, not a 404
    assert challenge.get_json()["kdf_salt"]
    login = api.post("/auth/login", {"email": "ghost@example.com", "auth_key": "whatever"})
    assert login.status_code == 401


def test_sync_requires_auth(api):
    assert api.get("/api/sync").status_code == 401


def test_list_and_item_crud_round_trips_blobs(api):
    api.post("/auth/register", register_payload("crud@example.com"))

    list_blob = base64.urlsafe_b64encode(b"OPAQUE-LIST-META").rstrip(b"=").decode()
    r = api.post("/api/lists", {"encrypted_meta": list_blob, "nonce": "bm9uY2U"})
    assert r.status_code == 201
    list_id = r.get_json()["id"]

    item_blob = base64.urlsafe_b64encode(b"OPAQUE-ITEM-PAYLOAD").rstrip(b"=").decode()
    r = api.post(
        "/api/items", {"list_id": list_id, "encrypted_payload": item_blob, "nonce": "bm9uY2U"}
    )
    assert r.status_code == 201
    item_id = r.get_json()["id"]

    data = api.get("/api/sync").get_json()
    assert [row["encrypted_meta"] for row in data["lists"]] == [list_blob]
    assert [row["encrypted_payload"] for row in data["items"]] == [item_blob]

    # Update then soft-delete the item; the deletion must surface in sync.
    new_blob = base64.urlsafe_b64encode(b"OPAQUE-ITEM-V2").rstrip(b"=").decode()
    api.put(f"/api/items/{item_id}", {"encrypted_payload": new_blob, "nonce": "bm9uY2U"})
    api.delete(f"/api/items/{item_id}")
    data = api.get("/api/sync").get_json()
    deleted = [row for row in data["items"] if row["id"] == item_id][0]
    assert deleted["deleted_at"] is not None


def test_households_are_isolated(app):
    a = _ApiClient(app.test_client())
    b = _ApiClient(app.test_client())
    a.post("/auth/register", register_payload("a@example.com"))
    b.post("/auth/register", register_payload("b@example.com"))

    blob = base64.urlsafe_b64encode(b"A-SECRET-LIST").rstrip(b"=").decode()
    a.post("/api/lists", {"encrypted_meta": blob, "nonce": "bm9uY2U"})

    assert len(a.get("/api/sync").get_json()["lists"]) == 1
    assert b.get("/api/sync").get_json()["lists"] == []  # B cannot see A's household


def test_database_holds_only_ciphertext_and_references(app, api):
    """The defining invariant: no plaintext content anywhere but the email (ADR-007)."""
    api.post("/auth/register", register_payload("blind@example.com", marker="ZZCIPHERZZ"))
    secret_blob = base64.urlsafe_b64encode(b"PLAINTEXT-WOULD-LEAK-HERE").rstrip(b"=").decode()
    api.post("/api/lists", {"encrypted_meta": secret_blob, "nonce": "bm9uY2U"})

    raw = open(app.config["DATABASE_PATH"], "rb").read()
    # The email is allowed plaintext; nothing we stored as a "decrypted" string should be
    # readable. The blob is stored verbatim (base64), and its decoded form never appears.
    assert b"blind@example.com" in raw  # email is the one plaintext identifier
    assert b"PLAINTEXT-WOULD-LEAK-HERE" not in raw  # decoded content must never be present
    assert secret_blob.encode() in raw  # the opaque blob is stored exactly as given

    # Schema check: content tables expose no plaintext content columns.
    cols = _columns(app.config["DATABASE_PATH"], "lists")
    assert "encrypted_meta" in cols and "name" not in cols and "title" not in cols
    cols = _columns(app.config["DATABASE_PATH"], "items")
    assert "encrypted_payload" in cols and "name" not in cols


def _columns(db_path, table):
    conn = sqlite3.connect(db_path)
    try:
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    finally:
        conn.close()


# Local import to avoid a circular conftest dependency at module load.
from conftest import ApiClient as _ApiClient  # noqa: E402
