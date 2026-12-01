"""Encrypted file attachments (PLAN.md F-104..F-106, F-108; ADR-017).

Two-step upload: a metadata row first (encrypted filename/type/file-key envelope plus the
declared ciphertext size, checked against the per-file cap and the household quota), then
the raw ciphertext blob. Blobs live on disk OUTSIDE the web root at ATTACHMENTS_PATH and
are streamed back verbatim; the server never holds a file key and cannot decrypt a byte.
"""

import os
import uuid

from flask import Response, current_app, jsonify, request, session

from ..auth import login_required
from . import _blob, _db, _household_id, _now_iso, bp

ALLOWED_PARENTS = ("money", "item")


def _attachments_dir() -> str:
    path = current_app.config["ATTACHMENTS_PATH"]
    os.makedirs(path, exist_ok=True)
    return path


def _blob_path(attachment_id: str) -> str:
    # ids are server-validated UUID-ish tokens; never trust them as raw paths.
    safe = "".join(c for c in attachment_id if c.isalnum() or c == "-")
    return os.path.join(_attachments_dir(), safe + ".bin")


def _household_usage(conn, household_id: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(size_bytes), 0) AS used FROM attachments "
        "WHERE household_id = ? AND deleted_at IS NULL",
        (household_id,),
    ).fetchone()
    return int(row["used"])


@bp.post("/attachments")
@login_required
def attachment_create():
    data = request.get_json(silent=True) or {}
    meta = _blob(data, "encrypted_meta")
    nonce = _blob(data, "nonce")
    parent_type = data.get("parent_type")
    parent_id = data.get("parent_id")
    size = data.get("size_bytes")
    if (
        meta is None
        or nonce is None
        or parent_type not in ALLOWED_PARENTS
        or not isinstance(parent_id, str)
        or len(parent_id) > 64
        or not isinstance(size, int)
        or size <= 0
    ):
        return jsonify(error="invalid_request"), 400
    if size > current_app.config["MAX_ATTACHMENT_BYTES"]:
        return jsonify(error="too_large"), 413

    attachment_id = data.get("id") or str(uuid.uuid4())
    if not isinstance(attachment_id, str) or len(attachment_id) > 64:
        return jsonify(error="invalid_request"), 400
    now = _now_iso()
    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        if not household_id:
            return jsonify(error="no_household"), 404
        if (
            _household_usage(conn, household_id) + size
            > current_app.config["ATTACHMENT_QUOTA_BYTES"]
        ):
            return jsonify(error="quota_exceeded"), 413
        existing = conn.execute(
            "SELECT household_id FROM attachments WHERE id = ?", (attachment_id,)
        ).fetchone()
        if existing:
            if existing["household_id"] != household_id:
                return jsonify(error="id_conflict"), 409
            return jsonify(id=attachment_id, updated_at=now), 200
        conn.execute(
            "INSERT INTO attachments (id, household_id, parent_type, parent_id, "
            "encrypted_meta, nonce, size_bytes, uploaded, created_at, updated_at, deleted_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, NULL)",
            (attachment_id, household_id, parent_type, parent_id, meta, nonce, size, now, now),
        )
    return jsonify(id=attachment_id, updated_at=now), 201


def _owned_attachment(conn, attachment_id: str, user_id: str):
    household_id = _household_id(conn, user_id)
    if not household_id:
        return None
    return conn.execute(
        "SELECT * FROM attachments WHERE id = ? AND household_id = ? AND deleted_at IS NULL",
        (attachment_id, household_id),
    ).fetchone()


@bp.put("/attachments/<attachment_id>/blob")
@login_required
def attachment_upload(attachment_id: str):
    """Receive the ciphertext blob. The body must match the declared size exactly; the
    server writes it to disk untouched and marks the row uploaded. The disk write happens
    OUTSIDE any database session so a slow multi-megabyte write never holds the WAL lock."""
    with _db() as conn:
        row = _owned_attachment(conn, attachment_id, session["user_id"])
        if row is None:
            return jsonify(error="not_found"), 404
        expected = row["size_bytes"]

    body = request.get_data(cache=False)
    if len(body) != expected:
        return jsonify(error="size_mismatch"), 400
    with open(_blob_path(attachment_id), "wb") as fh:
        fh.write(body)

    with _db() as conn:
        conn.execute(
            "UPDATE attachments SET uploaded = 1, updated_at = ? WHERE id = ?",
            (_now_iso(), attachment_id),
        )
    return jsonify(ok=True)


@bp.get("/attachments/<attachment_id>/blob")
@login_required
def attachment_download(attachment_id: str):
    with _db() as conn:
        row = _owned_attachment(conn, attachment_id, session["user_id"])
    if row is None or not row["uploaded"]:
        return jsonify(error="not_found"), 404
    path = _blob_path(attachment_id)
    if not os.path.exists(path):
        return jsonify(error="not_found"), 404

    def stream():
        with open(path, "rb") as fh:
            while chunk := fh.read(65536):
                yield chunk

    return Response(
        stream(),
        mimetype="application/octet-stream",
        headers={"Content-Length": str(row["size_bytes"]), "Cache-Control": "private, no-store"},
    )


@bp.delete("/attachments/<attachment_id>")
@login_required
def attachment_delete(attachment_id: str):
    now = _now_iso()
    with _db() as conn:
        row = _owned_attachment(conn, attachment_id, session["user_id"])
        if row is None:
            return jsonify(error="not_found"), 404
        conn.execute(
            "UPDATE attachments SET deleted_at = ?, updated_at = ? WHERE id = ?",
            (now, now, attachment_id),
        )
    # The meta row soft-deletes (so sync propagates); the ciphertext blob goes now.
    try:
        os.remove(_blob_path(attachment_id))
    except OSError:
        pass
    return jsonify(id=attachment_id, deleted_at=now)


def attachment_sync_rows(conn, household_id: str, since: str | None) -> list:
    sql = (
        "SELECT id, parent_type, parent_id, encrypted_meta, nonce, size_bytes, uploaded, "
        "created_at, updated_at, deleted_at FROM attachments WHERE household_id = ?"
    )
    args = [household_id]
    if since:
        sql += " AND updated_at > ?"
        args.append(since)
    return [dict(r) for r in conn.execute(sql + " ORDER BY created_at", args)]
