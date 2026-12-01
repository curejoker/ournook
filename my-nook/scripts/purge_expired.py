"""Purge expired and used tokens/invites for cron (PLAN.md F-076).

Removes rows from magic_tokens and invites that have either already been used or
whose expiry timestamp has passed.  Designed to be run nightly or more frequently
via a cron job.

The app writes expires_at / used_at as ISO-8601 strings in UTC (e.g.
"2026-01-15T23:59:00+00:00").  SQLite's TEXT sort order matches ISO-8601 for
timestamps in the same timezone, so a plain string comparison against
datetime.now(timezone.utc).isoformat() is correct.

Usage (cron):
    DATABASE_PATH=/srv/nook.db python scripts/purge_expired.py

Environment variables:
    DATABASE_PATH   Path to the live SQLite database file. Required.
"""

import os
import sqlite3
import sys
from datetime import datetime, timezone


def _require_env(name: str) -> str:
    """Return the value of an environment variable or exit with code 2."""
    value = os.environ.get(name, "").strip()
    if not value:
        print(f"Error: environment variable {name} is not set.", file=sys.stderr)
        sys.exit(2)
    return value


def main(argv: list[str] | None = None) -> None:  # noqa: ARG001
    """Run the purge.  argv is accepted for consistency with backup_db.py."""
    db_path = _require_env("DATABASE_PATH")

    now_iso = datetime.now(timezone.utc).isoformat()

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")

        cur_tokens = conn.execute(
            "DELETE FROM magic_tokens WHERE used_at IS NOT NULL OR expires_at < ?",
            (now_iso,),
        )
        tokens_deleted = cur_tokens.rowcount

        cur_invites = conn.execute(
            "DELETE FROM invites WHERE used_at IS NOT NULL OR expires_at < ?",
            (now_iso,),
        )
        invites_deleted = cur_invites.rowcount

        conn.commit()
    finally:
        conn.close()

    print(f"Purged: {tokens_deleted} magic_token(s), {invites_deleted} invite(s).")


if __name__ == "__main__":
    main()
