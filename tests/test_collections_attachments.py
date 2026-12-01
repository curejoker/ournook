"""Server-contract tests for Phase 5: collection tables and encrypted attachments.

Covers:
- POST/PUT/DELETE /api/{money|chores|reference}          (PLAN.md F-078..F-094)
- GET  /api/sync  returns money, chores, reference, attachments keys
- POST /api/attachments                                   (PLAN.md F-104)
- PUT  /api/attachments/<id>/blob                        (PLAN.md F-105)
- GET  /api/attachments/<id>/blob                        (PLAN.md F-106)
- DELETE /api/attachments/<id>                           (PLAN.md F-108)
- Per-file size cap (413 too_large), household quota (413 quota_exceeded), ADR-017
- Cross-household isolation for all endpoints
"""

import base64
import os

import pytest

from conftest import ApiClient, register_payload

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).rstrip(b"=").decode()


def _register(api, email: str):
    resp = api.post("/auth/register", register_payload(email))
    assert resp.status_code == 201
    return resp.get_json()


def _collection_body(tag: str = "BLOB") -> dict:
    return {"encrypted_payload": _b64(tag), "nonce": _b64("nonce-" + tag)}


def _attachment_meta_body(parent_type: str = "money", size: int = 100) -> dict:
    return {
        "encrypted_meta": _b64("META"),
        "nonce": _b64("nonce-meta"),
        "parent_type": parent_type,
        "parent_id": "parent-abc",
        "size_bytes": size,
    }


def _put_blob(api, attachment_id: str, raw: bytes):
    """Upload raw bytes as a blob; returns the Flask response."""
    return api.client.put(
        f"/api/attachments/{attachment_id}/blob",
        data=raw,
        headers={
            "X-Nook-CSRF": api._csrf(),
            "Content-Type": "application/octet-stream",
        },
    )


# ---------------------------------------------------------------------------
# GET /api/sync: Phase 5 keys present
# ---------------------------------------------------------------------------


def test_sync_includes_collection_and_attachment_keys(api):
    """A fresh household sync must expose money, chores, reference, and attachments keys."""
    _register(api, "sync-phase5@example.com")
    data = api.get("/api/sync").get_json()
    for key in ("money", "chores", "reference", "attachments"):
        assert key in data, f"sync missing key: {key}"


def test_sync_collection_keys_are_empty_arrays_for_fresh_household(api):
    """money, chores, reference, and attachments must all be [] for a brand-new household."""
    _register(api, "sync-empty@example.com")
    data = api.get("/api/sync").get_json()
    for key in ("money", "chores", "reference", "attachments"):
        assert data[key] == [], f"sync[{key!r}] should be [] for a fresh household"


# ---------------------------------------------------------------------------
# POST /api/{money|chores|reference}: create
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("table", ["money", "chores", "reference"])
def test_collection_create_201(api, table):
    """Creating a row in each collection table returns 201 with id and updated_at."""
    _register(api, f"coll-create-{table}@example.com")
    resp = api.post(f"/api/{table}", _collection_body(table.upper()))
    assert resp.status_code == 201
    body = resp.get_json()
    assert "id" in body
    assert "updated_at" in body


@pytest.mark.parametrize("table", ["money", "chores", "reference"])
def test_collection_create_idempotent(api, table):
    """Re-posting the same client id must return 200, not 201 (offline replay)."""
    _register(api, f"coll-idem-{table}@example.com")
    row_id = f"fixed-id-{table}"
    body = {**_collection_body(table.upper()), "id": row_id}
    first = api.post(f"/api/{table}", body)
    assert first.status_code == 201
    second = api.post(f"/api/{table}", body)
    assert second.status_code == 200
    assert second.get_json()["id"] == row_id


@pytest.mark.parametrize("table", ["money", "chores", "reference"])
def test_collection_create_400_missing_blob(api, table):
    """Missing encrypted_payload or nonce must yield 400."""
    _register(api, f"coll-bad-{table}@example.com")
    resp = api.post(f"/api/{table}", {"nonce": _b64("n")})
    assert resp.status_code == 400
    resp = api.post(f"/api/{table}", {"encrypted_payload": _b64("p")})
    assert resp.status_code == 400


@pytest.mark.parametrize("table", ["money", "chores", "reference"])
def test_collection_create_401_unauthenticated(api, table):
    """Unauthenticated create must be rejected with 401."""
    resp = api.post(f"/api/{table}", _collection_body())
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# PUT /api/{money|chores|reference}/<id>: update
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("table", ["money", "chores", "reference"])
def test_collection_update_200(api, table):
    """Updating an owned row returns 200 with updated_at."""
    _register(api, f"coll-upd-{table}@example.com")
    create_resp = api.post(f"/api/{table}", _collection_body("V1"))
    assert create_resp.status_code == 201
    row_id = create_resp.get_json()["id"]

    update_resp = api.put(f"/api/{table}/{row_id}", _collection_body("V2"))
    assert update_resp.status_code == 200
    body = update_resp.get_json()
    assert body["id"] == row_id
    assert "updated_at" in body


@pytest.mark.parametrize("table", ["money", "chores", "reference"])
def test_collection_update_404_other_household(app, table):
    """A user must not be able to update a row in another household."""
    alice = ApiClient(app.test_client())
    bob = ApiClient(app.test_client())
    _register(alice, f"coll-upd-alice-{table}@example.com")
    _register(bob, f"coll-upd-bob-{table}@example.com")

    create_resp = alice.post(f"/api/{table}", _collection_body("ALICE"))
    assert create_resp.status_code == 201
    row_id = create_resp.get_json()["id"]

    resp = bob.put(f"/api/{table}/{row_id}", _collection_body("BOB"))
    assert resp.status_code == 404


@pytest.mark.parametrize("table", ["money", "chores", "reference"])
def test_collection_update_400_missing_blob(api, table):
    """Missing blob fields on PUT must yield 400."""
    _register(api, f"coll-upd-bad-{table}@example.com")
    create_resp = api.post(f"/api/{table}", _collection_body("V1"))
    row_id = create_resp.get_json()["id"]
    resp = api.put(f"/api/{table}/{row_id}", {"nonce": _b64("n")})
    assert resp.status_code == 400


@pytest.mark.parametrize("table", ["money", "chores", "reference"])
def test_collection_update_401_unauthenticated(api, table):
    """Unauthenticated PUT must be rejected with 401."""
    resp = api.put(f"/api/{table}/any-id", _collection_body())
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# DELETE /api/{money|chores|reference}/<id>: soft delete
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("table", ["money", "chores", "reference"])
def test_collection_delete_soft_deletes_and_syncs(api, table):
    """Deleting a row sets deleted_at; the row must appear in sync with deleted_at set."""
    _register(api, f"coll-del-{table}@example.com")
    row_id = f"to-delete-{table}"
    api.post(f"/api/{table}", {**_collection_body("DEL"), "id": row_id})

    del_resp = api.delete(f"/api/{table}/{row_id}")
    assert del_resp.status_code == 200
    body = del_resp.get_json()
    assert body["id"] == row_id
    assert body["deleted_at"] is not None

    sync = api.get("/api/sync").get_json()
    matching = [r for r in sync[table] if r["id"] == row_id]
    assert len(matching) == 1
    assert matching[0]["deleted_at"] is not None


@pytest.mark.parametrize("table", ["money", "chores", "reference"])
def test_collection_delete_404_other_household(app, table):
    """A user must not be able to delete a row in another household."""
    alice = ApiClient(app.test_client())
    bob = ApiClient(app.test_client())
    _register(alice, f"coll-del-alice-{table}@example.com")
    _register(bob, f"coll-del-bob-{table}@example.com")

    create_resp = alice.post(f"/api/{table}", _collection_body("ALICE"))
    row_id = create_resp.get_json()["id"]

    resp = bob.delete(f"/api/{table}/{row_id}")
    assert resp.status_code == 404


@pytest.mark.parametrize("table", ["money", "chores", "reference"])
def test_collection_delete_401_unauthenticated(api, table):
    """Unauthenticated DELETE must be rejected with 401."""
    resp = api.delete(f"/api/{table}/any-id")
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# POST /api/attachments: metadata row
# ---------------------------------------------------------------------------


def test_attachment_create_201(api):
    """Creating an attachment metadata row returns 201 with id and updated_at."""
    _register(api, "att-create@example.com")
    resp = api.post("/api/attachments", _attachment_meta_body())
    assert resp.status_code == 201
    body = resp.get_json()
    assert "id" in body
    assert "updated_at" in body


def test_attachment_create_idempotent(api):
    """Re-posting the same attachment id returns 200, not 201."""
    _register(api, "att-idem@example.com")
    att_id = "fixed-att-id"
    body = {**_attachment_meta_body(), "id": att_id}
    first = api.post("/api/attachments", body)
    assert first.status_code == 201
    second = api.post("/api/attachments", body)
    assert second.status_code == 200
    assert second.get_json()["id"] == att_id


def test_attachment_create_bad_parent_type_400(api):
    """An unrecognised parent_type must yield 400."""
    _register(api, "att-bad-parent@example.com")
    body = {**_attachment_meta_body(), "parent_type": "list"}
    resp = api.post("/api/attachments", body)
    assert resp.status_code == 400


def test_attachment_create_missing_meta_400(api):
    """Missing encrypted_meta must yield 400."""
    _register(api, "att-bad-meta@example.com")
    body = {
        "nonce": _b64("n"),
        "parent_type": "money",
        "parent_id": "p",
        "size_bytes": 50,
    }
    resp = api.post("/api/attachments", body)
    assert resp.status_code == 400


def test_attachment_create_size_over_per_file_cap_413(api):
    """size_bytes > MAX_ATTACHMENT_BYTES (10485760) must yield 413 too_large."""
    _register(api, "att-toobig@example.com")
    body = {**_attachment_meta_body(size=10485761)}
    resp = api.post("/api/attachments", body)
    assert resp.status_code == 413
    assert resp.get_json()["error"] == "too_large"


def test_attachment_create_401_unauthenticated(api):
    """Unauthenticated POST must be rejected with 401."""
    resp = api.post("/api/attachments", _attachment_meta_body())
    assert resp.status_code == 401


def test_attachment_create_parent_type_item(api):
    """parent_type='item' is a valid parent type and must be accepted."""
    _register(api, "att-parent-item@example.com")
    resp = api.post("/api/attachments", _attachment_meta_body(parent_type="item"))
    assert resp.status_code == 201


def test_attachment_create_quota_exceeded_413(app):
    """When declared sizes would push the household over its quota, 413 quota_exceeded is returned.

    Monkeypatches ATTACHMENT_QUOTA_BYTES and MAX_ATTACHMENT_BYTES to values achievable without
    uploading real data (declared size_bytes alone is counted against the quota).
    """
    app.config["ATTACHMENT_QUOTA_BYTES"] = 15000
    app.config["MAX_ATTACHMENT_BYTES"] = 10000

    client = ApiClient(app.test_client())
    _register(client, "att-quota@example.com")

    first = client.post(
        "/api/attachments", {**_attachment_meta_body(size=9000), "id": "quota-att-1"}
    )
    assert first.status_code == 201

    second = client.post(
        "/api/attachments", {**_attachment_meta_body(size=9000), "id": "quota-att-2"}
    )
    assert second.status_code == 413
    assert second.get_json()["error"] == "quota_exceeded"


# ---------------------------------------------------------------------------
# PUT /api/attachments/<id>/blob: upload ciphertext
# ---------------------------------------------------------------------------


def test_attachment_blob_upload_200(api):
    """Uploading a blob whose length equals size_bytes returns 200 {ok: True}."""
    _register(api, "att-upload@example.com")
    raw = b"X" * 64
    meta_resp = api.post("/api/attachments", {**_attachment_meta_body(size=64)})
    assert meta_resp.status_code == 201
    att_id = meta_resp.get_json()["id"]

    resp = _put_blob(api, att_id, raw)
    assert resp.status_code == 200
    assert resp.get_json()["ok"] is True


def test_attachment_blob_upload_sets_uploaded_flag_in_sync(api):
    """After a successful blob upload, the sync row must show uploaded=1."""
    _register(api, "att-upload-flag@example.com")
    raw = b"Y" * 32
    meta_resp = api.post("/api/attachments", {**_attachment_meta_body(size=32)})
    att_id = meta_resp.get_json()["id"]

    _put_blob(api, att_id, raw)

    sync = api.get("/api/sync").get_json()
    row = next((a for a in sync["attachments"] if a["id"] == att_id), None)
    assert row is not None
    assert row["uploaded"] == 1


def test_attachment_blob_upload_size_mismatch_400(api):
    """A body that does not match size_bytes exactly must yield 400 size_mismatch."""
    _register(api, "att-mismatch@example.com")
    meta_resp = api.post("/api/attachments", {**_attachment_meta_body(size=64)})
    att_id = meta_resp.get_json()["id"]

    # send 63 bytes instead of 64
    resp = _put_blob(api, att_id, b"Z" * 63)
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "size_mismatch"


def test_attachment_blob_upload_404_not_owned(app):
    """Uploading a blob for an attachment in another household returns 404."""
    alice = ApiClient(app.test_client())
    bob = ApiClient(app.test_client())
    _register(alice, "att-upload-alice@example.com")
    _register(bob, "att-upload-bob@example.com")

    meta_resp = alice.post("/api/attachments", {**_attachment_meta_body(size=8)})
    att_id = meta_resp.get_json()["id"]

    resp = _put_blob(bob, att_id, b"B" * 8)
    assert resp.status_code == 404


def test_attachment_blob_upload_401_unauthenticated(api):
    """An unauthenticated blob upload must be rejected with 401.

    The CSRF token must still be present so the CSRF check passes first and the
    auth check fires (CSRF fires before login_required when there is no session).
    """
    resp = api.client.put(
        "/api/attachments/nonexistent/blob",
        data=b"data",
        headers={
            "X-Nook-CSRF": api._csrf(),
            "Content-Type": "application/octet-stream",
        },
    )
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# GET /api/attachments/<id>/blob: download ciphertext
# ---------------------------------------------------------------------------


def test_attachment_blob_download_returns_exact_bytes(api):
    """After upload, GET blob returns exactly the same bytes that were uploaded."""
    _register(api, "att-dl@example.com")
    raw = b"\x00\x01\x02\x03" * 16  # 64 bytes
    meta_resp = api.post("/api/attachments", {**_attachment_meta_body(size=64)})
    att_id = meta_resp.get_json()["id"]
    _put_blob(api, att_id, raw)

    resp = api.get(f"/api/attachments/{att_id}/blob")
    assert resp.status_code == 200
    assert resp.data == raw


def test_attachment_blob_download_404_before_upload(api):
    """GET blob before any upload returns 404."""
    _register(api, "att-dl-before@example.com")
    meta_resp = api.post("/api/attachments", {**_attachment_meta_body(size=16)})
    att_id = meta_resp.get_json()["id"]

    resp = api.get(f"/api/attachments/{att_id}/blob")
    assert resp.status_code == 404


def test_attachment_blob_download_404_unknown(api):
    """GET blob for a completely unknown attachment id returns 404."""
    _register(api, "att-dl-unk@example.com")
    resp = api.get("/api/attachments/does-not-exist/blob")
    assert resp.status_code == 404


def test_attachment_blob_download_404_other_household(app):
    """A user must not be able to download a blob owned by another household."""
    alice = ApiClient(app.test_client())
    bob = ApiClient(app.test_client())
    _register(alice, "att-dl-alice@example.com")
    _register(bob, "att-dl-bob@example.com")

    raw = b"SECRET" * 4
    meta_resp = alice.post("/api/attachments", {**_attachment_meta_body(size=len(raw))})
    att_id = meta_resp.get_json()["id"]
    _put_blob(alice, att_id, raw)

    resp = bob.get(f"/api/attachments/{att_id}/blob")
    assert resp.status_code == 404


def test_attachment_blob_download_401_unauthenticated(api):
    """Unauthenticated GET blob must be rejected with 401."""
    resp = api.client.get("/api/attachments/nonexistent/blob")
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# DELETE /api/attachments/<id>: soft-delete + blob removal
# ---------------------------------------------------------------------------


def test_attachment_delete_soft_deletes_sync_row(api):
    """Deleting an attachment soft-deletes the metadata row; sync reflects deleted_at."""
    _register(api, "att-del@example.com")
    meta_resp = api.post("/api/attachments", {**_attachment_meta_body(size=8)})
    att_id = meta_resp.get_json()["id"]
    _put_blob(api, att_id, b"\xff" * 8)

    del_resp = api.delete(f"/api/attachments/{att_id}")
    assert del_resp.status_code == 200
    body = del_resp.get_json()
    assert body["id"] == att_id
    assert body["deleted_at"] is not None

    sync = api.get("/api/sync").get_json()
    row = next((a for a in sync["attachments"] if a["id"] == att_id), None)
    assert row is not None
    assert row["deleted_at"] is not None


def test_attachment_delete_removes_blob_file_from_disk(app):
    """After deletion the .bin file must no longer exist on disk."""
    client = ApiClient(app.test_client())
    _register(client, "att-del-disk@example.com")

    meta_resp = client.post("/api/attachments", {**_attachment_meta_body(size=4)})
    att_id = meta_resp.get_json()["id"]
    _put_blob(client, att_id, b"\xab\xcd\xef\x01")

    # Verify the file exists before deletion.
    safe_id = "".join(c for c in att_id if c.isalnum() or c == "-")
    blob_path = os.path.join(app.config["ATTACHMENTS_PATH"], safe_id + ".bin")
    assert os.path.exists(blob_path), "blob file should exist after upload"

    client.delete(f"/api/attachments/{att_id}")
    assert not os.path.exists(blob_path), "blob file should be removed after deletion"


def test_attachment_delete_blob_get_returns_404_after_delete(api):
    """After deletion, GET blob must return 404."""
    _register(api, "att-del-get@example.com")
    meta_resp = api.post("/api/attachments", {**_attachment_meta_body(size=8)})
    att_id = meta_resp.get_json()["id"]
    _put_blob(api, att_id, b"\x00" * 8)

    api.delete(f"/api/attachments/{att_id}")

    resp = api.get(f"/api/attachments/{att_id}/blob")
    assert resp.status_code == 404


def test_attachment_delete_404_other_household(app):
    """A user must not be able to delete an attachment in another household."""
    alice = ApiClient(app.test_client())
    bob = ApiClient(app.test_client())
    _register(alice, "att-del-alice@example.com")
    _register(bob, "att-del-bob@example.com")

    meta_resp = alice.post("/api/attachments", _attachment_meta_body(size=4))
    att_id = meta_resp.get_json()["id"]

    resp = bob.delete(f"/api/attachments/{att_id}")
    assert resp.status_code == 404


def test_attachment_delete_404_unknown(api):
    """Deleting a non-existent attachment id returns 404."""
    _register(api, "att-del-unk@example.com")
    resp = api.delete("/api/attachments/does-not-exist")
    assert resp.status_code == 404


def test_attachment_delete_401_unauthenticated(api):
    """Unauthenticated DELETE must be rejected with 401."""
    resp = api.delete("/api/attachments/some-id")
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# GET /api/sync: collection and attachment rows round-trip
# ---------------------------------------------------------------------------


def test_sync_returns_collection_blob_verbatim(api):
    """Blobs stored in a collection table must be returned verbatim by /api/sync."""
    _register(api, "sync-coll-blob@example.com")
    blob = _b64("MONEY-OPAQUE-BLOB")
    resp = api.post("/api/money", {"encrypted_payload": blob, "nonce": _b64("n")})
    assert resp.status_code == 201
    row_id = resp.get_json()["id"]

    data = api.get("/api/sync").get_json()
    matching = [r for r in data["money"] if r["id"] == row_id]
    assert len(matching) == 1
    assert matching[0]["encrypted_payload"] == blob


def test_sync_attachment_row_present_after_meta_create(api):
    """An attachment metadata row must appear in sync immediately after POST /api/attachments."""
    _register(api, "sync-att-meta@example.com")
    meta_resp = api.post("/api/attachments", {**_attachment_meta_body(size=16)})
    att_id = meta_resp.get_json()["id"]

    data = api.get("/api/sync").get_json()
    row = next((a for a in data["attachments"] if a["id"] == att_id), None)
    assert row is not None
    assert row["uploaded"] == 0
    assert row["deleted_at"] is None
