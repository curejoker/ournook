"""API: households, lists, items, and delta sync (PLAN.md F-030, F-031, F-040).

Every content field is an opaque ciphertext blob plus a nonce; the server sorts and diffs
on plaintext references (`position`, `updated_at`) only and never reads content
(ARCHITECTURE.md §4–5). Blobs are treated as hostile: validated for type and size, never
interpreted.
"""

import uuid
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, request, session

from ..auth import login_required
from ..db import session as db_session

bp = Blueprint("api", __name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _db():
    return db_session(current_app.config["DATABASE_PATH"])


def _blob(data: dict, key: str):
    value = data.get(key)
    if not isinstance(value, str) or not value or len(value) > current_app.config["MAX_BLOB_BYTES"]:
        return None
    return value


def _household_id(conn, user_id: str):
    """The user's household, for content access. Pending members (invited, not yet
    admitted) get None: until an existing member admits them they may not read or
    write household rows, even ciphertext (the admission gate is server-enforced)."""
    row = conn.execute(
        "SELECT household_id FROM household_members WHERE user_id = ? AND status = 'active'",
        (user_id,),
    ).fetchone()
    return row["household_id"] if row else None


def _list_in_household(conn, list_id: str, household_id: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM lists WHERE id = ? AND household_id = ?", (list_id, household_id)
    ).fetchone()
    return row is not None


@bp.get("/bootstrap")
@login_required
def bootstrap():
    from ..auth import _bootstrap_payload

    with _db() as conn:
        return jsonify(_bootstrap_payload(conn, session["user_id"]))


@bp.get("/sync")
@login_required
def sync():
    """Pull every list and item in the household, optionally only those changed since a
    timestamp (delta sync; soft-deleted rows are included so deletions propagate)."""
    since = request.args.get("since")
    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        if not household_id:
            return jsonify(error="no_household"), 404

        list_sql = (
            "SELECT id, position, encrypted_meta, nonce, updated_at, deleted_at "
            "FROM lists WHERE household_id = ?"
        )
        list_args = [household_id]
        if since:
            list_sql += " AND updated_at > ?"
            list_args.append(since)
        lists = [dict(r) for r in conn.execute(list_sql + " ORDER BY position", list_args)]

        item_sql = (
            "SELECT i.id, i.list_id, i.position, i.encrypted_payload, i.nonce, "
            "i.created_at, i.updated_at, i.deleted_at FROM items i "
            "JOIN lists l ON l.id = i.list_id WHERE l.household_id = ?"
        )
        item_args = [household_id]
        if since:
            item_sql += " AND i.updated_at > ?"
            item_args.append(since)
        items = [dict(r) for r in conn.execute(item_sql + " ORDER BY i.position", item_args)]

        comment_sql = (
            "SELECT c.id, c.item_id, c.encrypted_payload, c.nonce, c.created_at, "
            "c.updated_at, c.deleted_at FROM comments c "
            "JOIN items i ON i.id = c.item_id JOIN lists l ON l.id = i.list_id "
            "WHERE l.household_id = ?"
        )
        comment_args = [household_id]
        if since:
            comment_sql += " AND c.updated_at > ?"
            comment_args.append(since)
        comments = [
            dict(r) for r in conn.execute(comment_sql + " ORDER BY c.created_at", comment_args)
        ]

        from .attachments import attachment_sync_rows
        from .automations import automation_sync_rows
        from .collections import collection_sync_rows

        extra = collection_sync_rows(conn, household_id, since)
        attachments = attachment_sync_rows(conn, household_id, since)
        automations = automation_sync_rows(conn, household_id, since)

    return jsonify(
        now=_now_iso(),
        lists=lists,
        items=items,
        comments=comments,
        attachments=attachments,
        automations=automations,
        **extra,
    )


@bp.post("/lists")
@login_required
def create_list():
    data = request.get_json(silent=True) or {}
    meta = _blob(data, "encrypted_meta")
    nonce = _blob(data, "nonce")
    if meta is None or nonce is None:
        return jsonify(error="invalid_request"), 400
    list_id = data.get("id") or str(uuid.uuid4())
    if not isinstance(list_id, str) or len(list_id) > 64:
        return jsonify(error="invalid_request"), 400
    now = _now_iso()

    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        if not household_id:
            return jsonify(error="no_household"), 404
        # Idempotent on the client-assigned UUID (BEST_PRACTICES.md §2); a foreign id is
        # a conflict, not a silent success.
        existing = conn.execute(
            "SELECT household_id FROM lists WHERE id = ?", (list_id,)
        ).fetchone()
        if existing:
            if existing["household_id"] != household_id:
                return jsonify(error="id_conflict"), 409
            return jsonify(id=list_id, updated_at=now), 200
        position = conn.execute(
            "SELECT COALESCE(MAX(position), 0) + 1 AS p FROM lists WHERE household_id = ?",
            (household_id,),
        ).fetchone()["p"]
        conn.execute(
            "INSERT INTO lists (id, household_id, position, encrypted_meta, nonce, updated_at, "
            "deleted_at) VALUES (?, ?, ?, ?, ?, ?, NULL)",
            (list_id, household_id, position, meta, nonce, now),
        )
    return jsonify(id=list_id, position=position, updated_at=now), 201


@bp.put("/lists/<list_id>")
@login_required
def update_list(list_id: str):
    data = request.get_json(silent=True) or {}
    meta = _blob(data, "encrypted_meta")
    nonce = _blob(data, "nonce")
    if meta is None or nonce is None:
        return jsonify(error="invalid_request"), 400
    now = _now_iso()
    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        if not household_id or not _list_in_household(conn, list_id, household_id):
            return jsonify(error="not_found"), 404
        conn.execute(
            "UPDATE lists SET encrypted_meta = ?, nonce = ?, updated_at = ? WHERE id = ?",
            (meta, nonce, now, list_id),
        )
    return jsonify(id=list_id, updated_at=now)


@bp.delete("/lists/<list_id>")
@login_required
def delete_list(list_id: str):
    now = _now_iso()
    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        if not household_id or not _list_in_household(conn, list_id, household_id):
            return jsonify(error="not_found"), 404
        # Soft-delete the list and its items so the deletion syncs like any other change.
        conn.execute(
            "UPDATE lists SET deleted_at = ?, updated_at = ? WHERE id = ?", (now, now, list_id)
        )
        conn.execute(
            "UPDATE items SET deleted_at = ?, updated_at = ? WHERE list_id = ? AND deleted_at IS NULL",
            (now, now, list_id),
        )
    return jsonify(id=list_id, deleted_at=now)


@bp.post("/items")
@login_required
def create_item():
    data = request.get_json(silent=True) or {}
    payload = _blob(data, "encrypted_payload")
    nonce = _blob(data, "nonce")
    list_id = data.get("list_id")
    if payload is None or nonce is None or not isinstance(list_id, str):
        return jsonify(error="invalid_request"), 400
    item_id = data.get("id") or str(uuid.uuid4())
    if not isinstance(item_id, str) or len(item_id) > 64:
        return jsonify(error="invalid_request"), 400
    now = _now_iso()

    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        if not household_id or not _list_in_household(conn, list_id, household_id):
            return jsonify(error="not_found"), 404
        existing = conn.execute(
            "SELECT l.household_id AS hid FROM items i JOIN lists l ON l.id = i.list_id "
            "WHERE i.id = ?",
            (item_id,),
        ).fetchone()
        if existing:
            if existing["hid"] != household_id:
                return jsonify(error="id_conflict"), 409
            return jsonify(id=item_id, updated_at=now), 200
        position = conn.execute(
            "SELECT COALESCE(MAX(position), 0) + 1 AS p FROM items WHERE list_id = ?",
            (list_id,),
        ).fetchone()["p"]
        conn.execute(
            "INSERT INTO items (id, list_id, position, encrypted_payload, nonce, created_at, "
            "updated_at, deleted_at) VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
            (item_id, list_id, position, payload, nonce, now, now),
        )
    return jsonify(id=item_id, list_id=list_id, position=position, updated_at=now), 201


@bp.put("/items/<item_id>")
@login_required
def update_item(item_id: str):
    data = request.get_json(silent=True) or {}
    payload = _blob(data, "encrypted_payload")
    nonce = _blob(data, "nonce")
    if payload is None or nonce is None:
        return jsonify(error="invalid_request"), 400
    now = _now_iso()
    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        row = conn.execute(
            "SELECT l.household_id AS hid FROM items i JOIN lists l ON l.id = i.list_id "
            "WHERE i.id = ?",
            (item_id,),
        ).fetchone()
        if not household_id or not row or row["hid"] != household_id:
            return jsonify(error="not_found"), 404
        conn.execute(
            "UPDATE items SET encrypted_payload = ?, nonce = ?, updated_at = ? WHERE id = ?",
            (payload, nonce, now, item_id),
        )
    return jsonify(id=item_id, updated_at=now)


@bp.delete("/items/<item_id>")
@login_required
def delete_item(item_id: str):
    now = _now_iso()
    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        row = conn.execute(
            "SELECT l.household_id AS hid FROM items i JOIN lists l ON l.id = i.list_id "
            "WHERE i.id = ?",
            (item_id,),
        ).fetchone()
        if not household_id or not row or row["hid"] != household_id:
            return jsonify(error="not_found"), 404
        conn.execute(
            "UPDATE items SET deleted_at = ?, updated_at = ? WHERE id = ?", (now, now, item_id)
        )
    return jsonify(id=item_id, deleted_at=now)


def _item_household(conn, item_id: str, include_deleted: bool = False):
    sql = (
        "SELECT l.household_id AS hid FROM items i JOIN lists l ON l.id = i.list_id "
        "WHERE i.id = ?"
    )
    if not include_deleted:
        sql += " AND i.deleted_at IS NULL"
    row = conn.execute(sql, (item_id,)).fetchone()
    return row["hid"] if row else None


@bp.post("/comments")
@login_required
def create_comment():
    """Add a comment to an item (F-096). The author lives inside the ciphertext (ADR-016),
    which also means deletion below is household-scoped, not author-scoped: the server
    cannot know authorship, so any member may remove a comment (household moderation).
    Soft-deleted items take no new comments (no orphaned ciphertext rows)."""
    data = request.get_json(silent=True) or {}
    payload = _blob(data, "encrypted_payload")
    nonce = _blob(data, "nonce")
    item_id = data.get("item_id")
    if payload is None or nonce is None or not isinstance(item_id, str):
        return jsonify(error="invalid_request"), 400
    comment_id = data.get("id") or str(uuid.uuid4())
    if not isinstance(comment_id, str) or len(comment_id) > 64:
        return jsonify(error="invalid_request"), 400
    now = _now_iso()
    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        if not household_id or _item_household(conn, item_id) != household_id:
            return jsonify(error="not_found"), 404
        existing = conn.execute(
            "SELECT item_id FROM comments WHERE id = ?", (comment_id,)
        ).fetchone()
        if existing:
            if _item_household(conn, existing["item_id"], include_deleted=True) != household_id:
                return jsonify(error="id_conflict"), 409
            return jsonify(id=comment_id, updated_at=now), 200
        conn.execute(
            "INSERT INTO comments (id, item_id, encrypted_payload, nonce, created_at, "
            "updated_at, deleted_at) VALUES (?, ?, ?, ?, ?, ?, NULL)",
            (comment_id, item_id, payload, nonce, now, now),
        )
    return jsonify(id=comment_id, item_id=item_id, updated_at=now), 201


@bp.delete("/comments/<comment_id>")
@login_required
def delete_comment(comment_id: str):
    now = _now_iso()
    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        row = conn.execute("SELECT item_id FROM comments WHERE id = ?", (comment_id,)).fetchone()
        # include_deleted: comments on a since-deleted item must stay removable.
        if (
            not household_id
            or not row
            or _item_household(conn, row["item_id"], include_deleted=True) != household_id
        ):
            return jsonify(error="not_found"), 404
        conn.execute(
            "UPDATE comments SET deleted_at = ?, updated_at = ? WHERE id = ?",
            (now, now, comment_id),
        )
    return jsonify(id=comment_id, deleted_at=now)


@bp.post("/lists/reorder")
@login_required
def reorder_lists():
    """Persist a new list order (F-032). Position integers are non-sensitive references;
    ids not in the payload keep their relative order after the reordered ones."""
    data = request.get_json(silent=True) or {}
    ids = data.get("list_ids")
    if not isinstance(ids, list) or not ids or len(ids) > 500:
        return jsonify(error="invalid_request"), 400
    if any(not isinstance(i, str) or len(i) > 64 for i in ids):
        return jsonify(error="invalid_request"), 400
    now = _now_iso()
    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        if not household_id:
            return jsonify(error="no_household"), 404
        for position, list_id in enumerate(ids, start=1):
            conn.execute(
                "UPDATE lists SET position = ?, updated_at = ? "
                "WHERE id = ? AND household_id = ?",
                (position, now, list_id, household_id),
            )
    return jsonify(ok=True, updated_at=now)


@bp.post("/lists/<list_id>/reorder")
@login_required
def reorder_items(list_id: str):
    """Persist a new item order within one list (F-032)."""
    data = request.get_json(silent=True) or {}
    ids = data.get("item_ids")
    if not isinstance(ids, list) or not ids or len(ids) > 2000:
        return jsonify(error="invalid_request"), 400
    if any(not isinstance(i, str) or len(i) > 64 for i in ids):
        return jsonify(error="invalid_request"), 400
    now = _now_iso()
    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        if not household_id or not _list_in_household(conn, list_id, household_id):
            return jsonify(error="not_found"), 404
        for position, item_id in enumerate(ids, start=1):
            conn.execute(
                "UPDATE items SET position = ?, updated_at = ? WHERE id = ? AND list_id = ?",
                (position, now, item_id, list_id),
            )
    return jsonify(ok=True, updated_at=now)


# Feature routes attach to this blueprint (imported last to avoid a cycle).
from . import attachments, automations, collections, household  # noqa: E402,F401
