"""Nightly encrypted-DB backup for cron (PLAN.md F-075).

Takes a hot backup of the Nook SQLite database to a dated file in a configurable
backup directory, runs a WAL checkpoint beforehand to keep the WAL small, and
prunes backups older than the retention window by parsing the date in each
filename.

Because the Nook database stores only ciphertext (ARCHITECTURE.md §6, CLAUDE.md §3),
every backup file is ciphertext too and requires no additional encryption pass. The
backup is still a faithful, self-contained copy of the live database.

Usage (cron):
    DATABASE_PATH=/srv/nook.db BACKUP_PATH=/srv/backups python scripts/backup_db.py

Environment variables:
    DATABASE_PATH           Path to the live SQLite database file. Required.
    BACKUP_PATH             Directory where backup files are written. Required.
    BACKUP_RETENTION_DAYS   How many days of backups to keep (default: 14).
"""

import argparse
import glob
import os
import sqlite3
import sys
from datetime import date, datetime, timedelta


def _require_env(name: str) -> str:
    """Return the value of an environment variable or exit with code 2."""
    value = os.environ.get(name, "").strip()
    if not value:
        print(f"Error: environment variable {name} is not set.", file=sys.stderr)
        sys.exit(2)
    return value


def main(argv: list[str] | None = None) -> None:
    """Run the backup.  argv is used only in tests to pass --date without touching sys.argv."""
    parser = argparse.ArgumentParser(description="Nook nightly DB backup (F-075)")
    parser.add_argument(
        "--date",
        metavar="YYYY-MM-DD",
        help="Override today's date (for testing)",
    )
    args = parser.parse_args(argv)

    db_path = _require_env("DATABASE_PATH")
    backup_dir = _require_env("BACKUP_PATH")
    retention_days = int(os.environ.get("BACKUP_RETENTION_DAYS", "14"))

    # Determine the date stamp for this backup.
    if args.date:
        backup_date = date.fromisoformat(args.date)
    else:
        backup_date = datetime.now().date()

    # Create the backup directory if it does not already exist.
    os.makedirs(backup_dir, exist_ok=True)

    dest_name = f"nook-{backup_date.isoformat()}.db"
    dest_path = os.path.join(backup_dir, dest_name)

    # Checkpoint the WAL so the backup captures a clean snapshot.
    src_conn = sqlite3.connect(db_path)
    try:
        src_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        dest_conn = sqlite3.connect(dest_path)
        try:
            src_conn.backup(dest_conn)
        finally:
            dest_conn.close()
    finally:
        src_conn.close()

    # Prune backup files older than the retention window, by filename date.
    cutoff = backup_date - timedelta(days=retention_days)
    pruned = 0
    pattern = os.path.join(backup_dir, "nook-*.db")
    for fpath in glob.glob(pattern):
        fname = os.path.basename(fpath)
        # Expected format: nook-YYYY-MM-DD.db
        stem = fname[len("nook-") : -len(".db")]
        try:
            file_date = date.fromisoformat(stem)
        except ValueError:
            continue  # skip files that do not match the naming scheme
        if file_date < cutoff:
            os.remove(fpath)
            pruned += 1

    print(f"Backup created: {dest_path}  |  pruned {pruned} old backup(s).")


if __name__ == "__main__":
    main()
