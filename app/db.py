"""SQLite access with WAL mode (ARCHITECTURE.md §6, BEST_PRACTICES.md §2).

The DB file lives OUTSIDE the web root (DATABASE_PATH). Parameterised queries only;
keep connections short-lived. Migrations are plain .sql files in migrations/, applied in
filename order and tracked in schema_migrations, so a fresh deploy and an upgrade both
converge on the same schema with no manual step.
"""

import os
import sqlite3
from contextlib import contextmanager

MIGRATIONS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "migrations")


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def session(path: str):
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(path: str, migrations_dir: str = MIGRATIONS_DIR) -> None:
    """Apply any unapplied migrations, in filename order. Idempotent.

    Databases created before the runner existed (0.1.x) have the 0001 tables but no
    schema_migrations record; detect that and record 0001 without re-running it.

    Caveat: sqlite3.executescript() auto-commits, so a crash between applying a script
    and recording it leaves the migration applied-but-unrecorded and the next start will
    fail re-running it. Recovery is one manual row:
    INSERT INTO schema_migrations VALUES ('<file>.sql', datetime('now')).
    """
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)

    with session(path) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(filename TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        applied = {r["filename"] for r in conn.execute("SELECT filename FROM schema_migrations")}
        legacy_db = (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'"
            ).fetchone()
            is not None
        )

        for fname in sorted(os.listdir(migrations_dir)):
            if not fname.endswith(".sql") or fname in applied:
                continue
            if fname == "0001_initial.sql" and legacy_db:
                pass  # schema already present from before the runner existed
            else:
                with open(os.path.join(migrations_dir, fname), "r", encoding="utf-8") as fh:
                    conn.executescript(fh.read())
            conn.execute(
                "INSERT INTO schema_migrations (filename, applied_at) "
                "VALUES (?, datetime('now'))",
                (fname,),
            )
