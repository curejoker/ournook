"""Tests for list and item reorder endpoints (PLAN.md F-032).

Covers POST /api/lists/reorder and POST /api/lists/<list_id>/reorder: auth
enforcement, position assignment, sync visibility, payload validation, and
household isolation.
"""

import base64

from conftest import ApiClient, register_payload

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).rstrip(b"=").decode()


def _make_list(api: ApiClient) -> str:
    resp = api.post("/api/lists", {"encrypted_meta": _b64("meta"), "nonce": _b64("nonce")})
    assert resp.status_code == 201
    return resp.get_json()["id"]


def _make_item(api: ApiClient, list_id: str) -> str:
    resp = api.post(
        "/api/items",
        {"list_id": list_id, "encrypted_payload": _b64("payload"), "nonce": _b64("nonce")},
    )
    assert resp.status_code == 201
    return resp.get_json()["id"]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_reorder_items(api):
    """Create 3 items, reorder them in reverse, verify sync reflects new positions."""
    api.post("/auth/register", register_payload("reorder-items@example.com"))
    list_id = _make_list(api)

    id_a = _make_item(api, list_id)
    id_b = _make_item(api, list_id)
    id_c = _make_item(api, list_id)

    # Capture original updated_at values so we can confirm they change.
    before = {
        row["id"]: row["updated_at"]
        for row in api.get("/api/sync").get_json()["items"]
        if row["list_id"] == list_id
    }

    reversed_order = [id_c, id_b, id_a]
    resp = api.post(f"/api/lists/{list_id}/reorder", {"item_ids": reversed_order})
    assert resp.status_code == 200
    assert resp.get_json()["ok"] is True

    items_after = {
        row["id"]: row
        for row in api.get("/api/sync").get_json()["items"]
        if row["list_id"] == list_id
    }

    # Positions are assigned 1..n in payload order.
    assert items_after[id_c]["position"] == 1
    assert items_after[id_b]["position"] == 2
    assert items_after[id_a]["position"] == 3

    # updated_at must have advanced for all three items.
    for item_id in (id_a, id_b, id_c):
        assert items_after[item_id]["updated_at"] > before[item_id]


def test_reorder_lists(api):
    """Create 3 lists, reorder them in reverse, verify sync returns new positions."""
    api.post("/auth/register", register_payload("reorder-lists@example.com"))

    id_1 = _make_list(api)
    id_2 = _make_list(api)
    id_3 = _make_list(api)

    before = {row["id"]: row["updated_at"] for row in api.get("/api/sync").get_json()["lists"]}

    reversed_order = [id_3, id_2, id_1]
    resp = api.post("/api/lists/reorder", {"list_ids": reversed_order})
    assert resp.status_code == 200
    assert resp.get_json()["ok"] is True

    lists_after = {row["id"]: row for row in api.get("/api/sync").get_json()["lists"]}

    assert lists_after[id_3]["position"] == 1
    assert lists_after[id_2]["position"] == 2
    assert lists_after[id_1]["position"] == 3

    for list_id in (id_1, id_2, id_3):
        assert lists_after[list_id]["updated_at"] > before[list_id]


def test_reorder_requires_auth(api):
    """Unauthenticated requests to both reorder endpoints must return 401."""
    # No registration — the api fixture's client has no session.
    resp = api.post("/api/lists/reorder", {"list_ids": ["x"]})
    assert resp.status_code == 401

    resp = api.post("/api/lists/some-id/reorder", {"item_ids": ["x"]})
    assert resp.status_code == 401


def test_reorder_rejects_bad_payload(api):
    """Non-list body and empty list both return 400 for both endpoints."""
    api.post("/auth/register", register_payload("bad-payload@example.com"))
    list_id = _make_list(api)

    # item_ids not a list.
    resp = api.post(f"/api/lists/{list_id}/reorder", {"item_ids": "not-a-list"})
    assert resp.status_code == 400

    # item_ids is an empty list.
    resp = api.post(f"/api/lists/{list_id}/reorder", {"item_ids": []})
    assert resp.status_code == 400

    # list_ids not a list.
    resp = api.post("/api/lists/reorder", {"list_ids": "not-a-list"})
    assert resp.status_code == 400

    # list_ids is an empty list.
    resp = api.post("/api/lists/reorder", {"list_ids": []})
    assert resp.status_code == 400


def test_reorder_foreign_list_404(app):
    """User B cannot reorder a list that belongs to user A's household."""
    a = ApiClient(app.test_client())
    b = ApiClient(app.test_client())

    a.post("/auth/register", register_payload("reorder-a@example.com"))
    b.post("/auth/register", register_payload("reorder-b@example.com"))

    list_id = _make_list(a)
    item_id = _make_item(a, list_id)

    # B tries to reorder A's list items.
    resp = b.post(f"/api/lists/{list_id}/reorder", {"item_ids": [item_id]})
    assert resp.status_code == 404


def test_reorder_ignores_foreign_ids(api):
    """A bogus item id in the payload is silently skipped; real items get
    positions equal to their index+1 in the supplied payload."""
    api.post("/auth/register", register_payload("ignore-foreign@example.com"))
    list_id = _make_list(api)

    id_a = _make_item(api, list_id)
    id_b = _make_item(api, list_id)

    bogus = "00000000-0000-0000-0000-000000000000"
    payload_order = [id_b, bogus, id_a]

    resp = api.post(f"/api/lists/{list_id}/reorder", {"item_ids": payload_order})
    assert resp.status_code == 200

    items_after = {
        row["id"]: row
        for row in api.get("/api/sync").get_json()["items"]
        if row["list_id"] == list_id
    }

    # id_b is at index 0 → position 1; id_a is at index 2 → position 3.
    assert items_after[id_b]["position"] == 1
    assert items_after[id_a]["position"] == 3
