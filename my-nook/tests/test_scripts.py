"""Tests for scripts/backup_db.py and scripts/purge_expired.py (PLAN.md F-075, F-076).

Uses the existing `app` fixture to obtain a real, fully-migrated SQLite database, then
drives the scripts through their main() entry points with monkeypatched environment
variables.  No Flask internals are imported from the scripts themselves.
"""

import importlib.util
import os
import sqlite3
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Helper: load a script as a module without installing it as a package.
# ---------------------------------------------------------------------------

_SCRIPTS_DIR = Path(__file__).parent.parent / "scripts"


def _load_script(name: str):
    """Import scripts/<name>.py and return the module object."""
    if _SCRIPTS_DIR not in sys.path:
        sys.path.insert(0, str(_SCRIPTS_DIR))
    spec = importlib.util.spec_from_file_location(name, _SCRIPTS_DIR / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------
# F-075  backup_db
# ---------------------------------------------------------------------------


class TestBackupDb:
    def test_backup_creates_dated_file(self, app, tmp_path, monkeypatch):
        """main() creates a nook-YYYY-MM-DD.db file in BACKUP_PATH."""
        db_path = app.config["DATABASE_PATH"]
        backup_dir = str(tmp_path / "backups")

        monkeypatch.setenv("DATABASE_PATH", db_path)
        monkeypatch.setenv("BACKUP_PATH", backup_dir)
        monkeypatch.delenv("BACKUP_RETENTION_DAYS", raising=False)

        backup_db = _load_script("backup_db")
        backup_db.main(["--date", "2026-06-01"])

        expected = os.path.join(backup_dir, "nook-2026-06-01.db")
        assert os.path.isfile(expected), "Backup file was not created."

    def test_backup_file_is_valid_sqlite_with_users_table(self, app, tmp_path, monkeypatch):
        """The backup is a valid SQLite database that contains the users table."""
        db_path = app.config["DATABASE_PATH"]
        backup_dir = str(tmp_path / "backups2")

        monkeypatch.setenv("DATABASE_PATH", db_path)
        monkeypatch.setenv("BACKUP_PATH", backup_dir)
        monkeypatch.delenv("BACKUP_RETENTION_DAYS", raising=False)

        backup_db = _load_script("backup_db")
        backup_db.main(["--date", "2026-06-02"])

        backup_path = os.path.join(backup_dir, "nook-2026-06-02.db")
        conn = sqlite3.connect(backup_path)
        try:
            row = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'"
            ).fetchone()
        finally:
            conn.close()
        assert row is not None, "Backup does not contain the users table."

    def test_backup_creates_backup_path_if_missing(self, app, tmp_path, monkeypatch):
        """main() creates BACKUP_PATH automatically if it does not yet exist."""
        db_path = app.config["DATABASE_PATH"]
        backup_dir = str(tmp_path / "deep" / "nested" / "backups")

        monkeypatch.setenv("DATABASE_PATH", db_path)
        monkeypatch.setenv("BACKUP_PATH", backup_dir)
        monkeypatch.delenv("BACKUP_RETENTION_DAYS", raising=False)

        backup_db = _load_script("backup_db")
        backup_db.main(["--date", "2026-06-03"])

        assert os.path.isdir(backup_dir)

    def test_retention_prunes_old_files(self, app, tmp_path, monkeypatch):
        """Files with dates older than the retention window are deleted."""
        db_path = app.config["DATABASE_PATH"]
        backup_dir = tmp_path / "backups_prune"
        backup_dir.mkdir()

        # Pre-create a file with a very old date in its name.
        old_file = backup_dir / "nook-2020-01-01.db"
        old_file.write_bytes(b"placeholder")

        # Also pre-create a file that is within the window (1 day old).
        recent_date = (datetime(2026, 6, 10) - timedelta(days=1)).date().isoformat()
        recent_file = backup_dir / f"nook-{recent_date}.db"
        recent_file.write_bytes(b"placeholder")

        monkeypatch.setenv("DATABASE_PATH", db_path)
        monkeypatch.setenv("BACKUP_PATH", str(backup_dir))
        monkeypatch.setenv("BACKUP_RETENTION_DAYS", "14")

        backup_db = _load_script("backup_db")
        # Run with "today" = 2026-06-10; cutoff = 2026-05-27; 2020-01-01 is older, recent is not.
        backup_db.main(["--date", "2026-06-10"])

        assert not old_file.exists(), "Old backup file should have been pruned."
        assert recent_file.exists(), "Recent backup file should not have been pruned."

    def test_exits_2_when_database_path_missing(self, tmp_path, monkeypatch):
        """Exit code 2 when DATABASE_PATH is not set."""
        monkeypatch.delenv("DATABASE_PATH", raising=False)
        monkeypatch.setenv("BACKUP_PATH", str(tmp_path))

        backup_db = _load_script("backup_db")
        with pytest.raises(SystemExit) as exc_info:
            backup_db.main([])
        assert exc_info.value.code == 2

    def test_exits_2_when_backup_path_missing(self, app, monkeypatch):
        """Exit code 2 when BACKUP_PATH is not set."""
        monkeypatch.setenv("DATABASE_PATH", app.config["DATABASE_PATH"])
        monkeypatch.delenv("BACKUP_PATH", raising=False)

        backup_db = _load_script("backup_db")
        with pytest.raises(SystemExit) as exc_info:
            backup_db.main([])
        assert exc_info.value.code == 2


# ---------------------------------------------------------------------------
# F-076  purge_expired
# ---------------------------------------------------------------------------


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _insert_magic_token(
    db_path: str,
    *,
    used: bool,
    expired: bool,
) -> str:
    """Insert a magic_token row and return its id."""
    row_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    expires_at = _iso(now - timedelta(hours=1)) if expired else _iso(now + timedelta(hours=1))
    used_at = _iso(now) if used else None
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO magic_tokens (id, user_id, token_hash, purpose, expires_at, used_at) "
            "VALUES (?, NULL, ?, 'login', ?, ?)",
            (row_id, uuid.uuid4().hex, expires_at, used_at),
        )
        conn.commit()
    finally:
        conn.close()
    return row_id


def _insert_invite(
    db_path: str,
    household_id: str,
    invited_by: str,
    *,
    used: bool,
    expired: bool,
) -> str:
    """Insert an invite row and return its id."""
    row_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    expires_at = _iso(now - timedelta(hours=1)) if expired else _iso(now + timedelta(hours=1))
    used_at = _iso(now) if used else None
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO invites "
            "(id, household_id, email, token_hash, invited_by, expires_at, used_at, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                row_id,
                household_id,
                f"{row_id[:8]}@example.com",
                uuid.uuid4().hex,
                invited_by,
                expires_at,
                used_at,
                _iso(now),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return row_id


def _setup_household(db_path: str) -> tuple[str, str]:
    """Create a bare user + household so invites have a valid FK target.  Returns (user_id, household_id)."""
    user_id = str(uuid.uuid4())
    household_id = str(uuid.uuid4())
    now = _iso(datetime.now(timezone.utc))
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO users (id, email, auth_hash, kdf_salt, kdf_params, public_key, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, f"{user_id[:8]}@example.com", "hash", "salt", "{}", "pubkey", now),
        )
        conn.execute(
            "INSERT INTO households (id, created_at) VALUES (?, ?)",
            (household_id, now),
        )
        conn.execute(
            "INSERT INTO household_members "
            "(household_id, user_id, role, status, joined_at) VALUES (?, ?, 'owner', 'active', ?)",
            (household_id, user_id, now),
        )
        conn.commit()
    finally:
        conn.close()
    return user_id, household_id


class TestPurgeExpired:
    def test_purge_deletes_used_magic_token(self, app, monkeypatch):
        """A used magic_token is deleted regardless of expiry."""
        db_path = app.config["DATABASE_PATH"]
        row_id = _insert_magic_token(db_path, used=True, expired=False)

        monkeypatch.setenv("DATABASE_PATH", db_path)
        purge_expired = _load_script("purge_expired")
        purge_expired.main()

        conn = sqlite3.connect(db_path)
        try:
            row = conn.execute("SELECT 1 FROM magic_tokens WHERE id = ?", (row_id,)).fetchone()
        finally:
            conn.close()
        assert row is None, "Used magic_token should have been deleted."

    def test_purge_deletes_expired_magic_token(self, app, monkeypatch):
        """An expired (but unused) magic_token is deleted."""
        db_path = app.config["DATABASE_PATH"]
        row_id = _insert_magic_token(db_path, used=False, expired=True)

        monkeypatch.setenv("DATABASE_PATH", db_path)
        purge_expired = _load_script("purge_expired")
        purge_expired.main()

        conn = sqlite3.connect(db_path)
        try:
            row = conn.execute("SELECT 1 FROM magic_tokens WHERE id = ?", (row_id,)).fetchone()
        finally:
            conn.close()
        assert row is None, "Expired magic_token should have been deleted."

    def test_purge_keeps_unexpired_unused_magic_token(self, app, monkeypatch):
        """A valid (unexpired, unused) magic_token is not deleted."""
        db_path = app.config["DATABASE_PATH"]
        row_id = _insert_magic_token(db_path, used=False, expired=False)

        monkeypatch.setenv("DATABASE_PATH", db_path)
        purge_expired = _load_script("purge_expired")
        purge_expired.main()

        conn = sqlite3.connect(db_path)
        try:
            row = conn.execute("SELECT 1 FROM magic_tokens WHERE id = ?", (row_id,)).fetchone()
        finally:
            conn.close()
        assert row is not None, "Unexpired, unused magic_token must not be deleted."

    def test_purge_deletes_used_invite(self, app, monkeypatch):
        """A used invite is deleted."""
        db_path = app.config["DATABASE_PATH"]
        user_id, household_id = _setup_household(db_path)
        row_id = _insert_invite(db_path, household_id, user_id, used=True, expired=False)

        monkeypatch.setenv("DATABASE_PATH", db_path)
        purge_expired = _load_script("purge_expired")
        purge_expired.main()

        conn = sqlite3.connect(db_path)
        try:
            row = conn.execute("SELECT 1 FROM invites WHERE id = ?", (row_id,)).fetchone()
        finally:
            conn.close()
        assert row is None, "Used invite should have been deleted."

    def test_purge_deletes_expired_invite(self, app, monkeypatch):
        """An expired invite is deleted."""
        db_path = app.config["DATABASE_PATH"]
        user_id, household_id = _setup_household(db_path)
        row_id = _insert_invite(db_path, household_id, user_id, used=False, expired=True)

        monkeypatch.setenv("DATABASE_PATH", db_path)
        purge_expired = _load_script("purge_expired")
        purge_expired.main()

        conn = sqlite3.connect(db_path)
        try:
            row = conn.execute("SELECT 1 FROM invites WHERE id = ?", (row_id,)).fetchone()
        finally:
            conn.close()
        assert row is None, "Expired invite should have been deleted."

    def test_purge_keeps_unexpired_unused_invite(self, app, monkeypatch):
        """A valid (unexpired, unused) invite is not deleted."""
        db_path = app.config["DATABASE_PATH"]
        user_id, household_id = _setup_household(db_path)
        row_id = _insert_invite(db_path, household_id, user_id, used=False, expired=False)

        monkeypatch.setenv("DATABASE_PATH", db_path)
        purge_expired = _load_script("purge_expired")
        purge_expired.main()

        conn = sqlite3.connect(db_path)
        try:
            row = conn.execute("SELECT 1 FROM invites WHERE id = ?", (row_id,)).fetchone()
        finally:
            conn.close()
        assert row is not None, "Unexpired, unused invite must not be deleted."

    def test_exits_2_when_database_path_missing(self, monkeypatch):
        """Exit code 2 when DATABASE_PATH is not set."""
        monkeypatch.delenv("DATABASE_PATH", raising=False)

        purge_expired = _load_script("purge_expired")
        with pytest.raises(SystemExit) as exc_info:
            purge_expired.main()
        assert exc_info.value.code == 2
