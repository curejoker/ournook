"""Household ciphertext collections: money, chores, reference (PLAN.md F-078..F-094).

One generic CRUD surface for the three Phase 5 tables, which are shaped identically to
items: id + encrypted_payload + nonce + timestamps. The row type (expense, settlement,
bill, chore, note, contact, settings) lives inside the ciphertext; splitting, balances,
rotation, and summaries are all computed client-side (ADR-015, ADR-016). The server
stores, scopes, and syncs blobs; it never interprets them.
"""

import uuid

from flask import jsonify, request, session

from ..auth import login_required
from . import _blob, _db, _household_id, _now_iso, bp

COLLECTIONS = ("money", "chores", "reference")


def _table_guard(name: str):
    # Route converters pass arbitrary strings; only whitelisted table names reach SQL.
    return name if name in COLLECTIONS else None


@bp.post("/<any(money, chores, reference):table>")
@login_required
def collection_create(table: str):
    data = request.get_json(silent=True) or {}
    payload = _blob(data, "encrypted_payload")
    nonce = _blob(data, "nonce")
    if payload is None or nonce is None:
        return jsonify(error="invalid_request"), 400
    row_id = data.get("id") or str(uuid.uuid4())
    if not isinstance(row_id, str) or len(row_id) > 64:
        return jsonify(error="invalid_request"), 400
    now = _now_iso()
    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        if not household_id:
            return jsonify(error="no_household"), 404
        # Idempotent on the client-assigned id (offline replay, deterministic bill
        # instances): a duplicate create is acknowledged, never doubled. The id must
        # belong to THIS household; a foreign id is a conflict, not a silent success
        # (otherwise an id squatted in another household makes our create a no-op).
        existing = conn.execute(
            f"SELECT household_id FROM {table} WHERE id = ?", (row_id,)
        ).fetchone()
        if existing:
            if existing["household_id"] != household_id:
                return jsonify(error="id_conflict"), 409
            return jsonify(id=row_id, updated_at=now), 200
        conn.execute(
            f"INSERT INTO {table} (id, household_id, encrypted_payload, nonce, created_at, "
            "updated_at, deleted_at) VALUES (?, ?, ?, ?, ?, ?, NULL)",
            (row_id, household_id, payload, nonce, now, now),
        )
    return jsonify(id=row_id, updated_at=now), 201


@bp.put("/<any(money, chores, reference):table>/<row_id>")
@login_required
def collection_update(table: str, row_id: str):
    data = request.get_json(silent=True) or {}
    payload = _blob(data, "encrypted_payload")
    nonce = _blob(data, "nonce")
    if payload is None or nonce is None:
        return jsonify(error="invalid_request"), 400
    now = _now_iso()
    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        owned = (
            household_id
            and conn.execute(
                f"SELECT 1 FROM {table} WHERE id = ? AND household_id = ?",
                (row_id, household_id),
            ).fetchone()
        )
        if not owned:
            return jsonify(error="not_found"), 404
        conn.execute(
            f"UPDATE {table} SET encrypted_payload = ?, nonce = ?, updated_at = ? WHERE id = ?",
            (payload, nonce, now, row_id),
        )
    return jsonify(id=row_id, updated_at=now)


@bp.delete("/<any(money, chores, reference):table>/<row_id>")
@login_required
def collection_delete(table: str, row_id: str):
    now = _now_iso()
    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        owned = (
            household_id
            and conn.execute(
                f"SELECT 1 FROM {table} WHERE id = ? AND household_id = ?",
                (row_id, household_id),
            ).fetchone()
        )
        if not owned:
            return jsonify(error="not_found"), 404
        conn.execute(
            f"UPDATE {table} SET deleted_at = ?, updated_at = ? WHERE id = ?",
            (now, now, row_id),
        )
    return jsonify(id=row_id, deleted_at=now)


def collection_sync_rows(conn, household_id: str, since: str | None) -> dict:
    """Delta rows for every collection, merged into /api/sync's response."""
    out = {}
    for table in COLLECTIONS:
        sql = (
            f"SELECT id, encrypted_payload, nonce, created_at, updated_at, deleted_at "
            f"FROM {table} WHERE household_id = ?"
        )
        args = [household_id]
        if since:
            sql += " AND updated_at > ?"
            args.append(since)
        out[table] = [dict(r) for r in conn.execute(sql + " ORDER BY created_at", args)]
    return out
