"""Automations: encrypted rules on a visible schedule (PLAN.md F-098..F-103; ADR-016).

The payload (what to do) is ciphertext; the cadence fields are the references the cron
scheduler (scripts/cron_scheduler.py, F-100) needs to fire content-free reminders and
advance the watermark. Materialization of due occurrences is client-side (F-101): the
server can schedule, it can never create content.
"""

import uuid

from flask import jsonify, request, session

from ..auth import login_required
from . import _blob, _db, _household_id, _now_iso, bp

MIN_INTERVAL = 3600  # 1 hour; anything tighter is abuse, not housekeeping
MAX_INTERVAL = 31536000  # 1 year


def _valid_interval(value):
    return isinstance(value, int) and MIN_INTERVAL <= value <= MAX_INTERVAL


def _normalize_next_run(value):
    """Parse and normalize a client timestamp to aware UTC isoformat (+00:00 suffix).

    Rejecting naive timestamps keeps the cron's datetime math safe, and normalizing the
    suffix keeps SQLite's lexicographic `next_run <= now` comparison exact (a JS 'Z'
    suffix would sort after '+00:00' at the boundary and slip one cron cycle)."""
    from datetime import datetime, timezone

    if not isinstance(value, str) or len(value) > 64:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc).isoformat()


@bp.post("/automations")
@login_required
def automation_create():
    data = request.get_json(silent=True) or {}
    payload = _blob(data, "encrypted_payload")
    nonce = _blob(data, "nonce")
    interval = data.get("interval_seconds")
    next_run = _normalize_next_run(data.get("next_run"))
    if payload is None or nonce is None or not _valid_interval(interval) or next_run is None:
        return jsonify(error="invalid_request"), 400
    remind = 1 if data.get("remind") else 0
    row_id = data.get("id") or str(uuid.uuid4())
    if not isinstance(row_id, str) or len(row_id) > 64:
        return jsonify(error="invalid_request"), 400
    now = _now_iso()
    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        if not household_id:
            return jsonify(error="no_household"), 404
        existing = conn.execute(
            "SELECT household_id FROM automations WHERE id = ?", (row_id,)
        ).fetchone()
        if existing:
            if existing["household_id"] != household_id:
                return jsonify(error="id_conflict"), 409
            return jsonify(id=row_id, updated_at=now), 200
        conn.execute(
            "INSERT INTO automations (id, household_id, encrypted_payload, nonce, "
            "interval_seconds, next_run, last_run, enabled, remind, created_at, updated_at, "
            "deleted_at) VALUES (?, ?, ?, ?, ?, ?, NULL, 1, ?, ?, ?, NULL)",
            (row_id, household_id, payload, nonce, interval, next_run, remind, now, now),
        )
    return jsonify(id=row_id, updated_at=now), 201


@bp.put("/automations/<row_id>")
@login_required
def automation_update(row_id: str):
    """Update the rule and/or its schedule mechanics (enable/pause, next_run advance after
    a client-side materialization or a manual run; F-101, F-102, F-103)."""
    data = request.get_json(silent=True) or {}
    sets, args = [], []
    if "encrypted_payload" in data:
        payload = _blob(data, "encrypted_payload")  # size-capped value or None
        nonce = _blob(data, "nonce")
        if payload is None or nonce is None:
            return jsonify(error="invalid_request"), 400
        sets += ["encrypted_payload = ?", "nonce = ?"]
        args += [payload, nonce]
    # interval and next_run update independently (advancing the watermark alone is the
    # natural post-materialization call).
    if "interval_seconds" in data:
        if not _valid_interval(data.get("interval_seconds")):
            return jsonify(error="invalid_request"), 400
        sets.append("interval_seconds = ?")
        args.append(data["interval_seconds"])
    if "next_run" in data:
        next_run = _normalize_next_run(data.get("next_run"))
        if next_run is None:
            return jsonify(error="invalid_request"), 400
        sets.append("next_run = ?")
        args.append(next_run)
    if "enabled" in data:
        sets.append("enabled = ?")
        args.append(1 if data["enabled"] else 0)
    if "remind" in data:
        sets.append("remind = ?")
        args.append(1 if data["remind"] else 0)
    if not sets:
        return jsonify(error="invalid_request"), 400

    now = _now_iso()
    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        owned = (
            household_id
            and conn.execute(
                "SELECT 1 FROM automations WHERE id = ? AND household_id = ? "
                "AND deleted_at IS NULL",
                (row_id, household_id),
            ).fetchone()
        )
        if not owned:
            return jsonify(error="not_found"), 404
        conn.execute(
            f"UPDATE automations SET {', '.join(sets)}, updated_at = ? WHERE id = ?",
            (*args, now, row_id),
        )
    return jsonify(id=row_id, updated_at=now)


@bp.delete("/automations/<row_id>")
@login_required
def automation_delete(row_id: str):
    now = _now_iso()
    with _db() as conn:
        household_id = _household_id(conn, session["user_id"])
        owned = (
            household_id
            and conn.execute(
                "SELECT 1 FROM automations WHERE id = ? AND household_id = ?",
                (row_id, household_id),
            ).fetchone()
        )
        if not owned:
            return jsonify(error="not_found"), 404
        conn.execute(
            "UPDATE automations SET deleted_at = ?, updated_at = ?, enabled = 0 WHERE id = ?",
            (now, now, row_id),
        )
    return jsonify(id=row_id, deleted_at=now)


def automation_sync_rows(conn, household_id: str, since: str | None) -> list:
    sql = (
        "SELECT id, encrypted_payload, nonce, interval_seconds, next_run, last_run, "
        "enabled, remind, created_at, updated_at, deleted_at FROM automations "
        "WHERE household_id = ?"
    )
    args = [household_id]
    if since:
        sql += " AND updated_at > ?"
        args.append(since)
    return [dict(r) for r in conn.execute(sql + " ORDER BY created_at", args)]
