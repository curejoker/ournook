"""Tests for the automation endpoints and cron scheduler (PLAN.md F-098..F-103; ADR-016).

Covers:
- POST   /api/automations          (F-098, F-099)
- PUT    /api/automations/<id>     (F-102)
- DELETE /api/automations/<id>     (F-103)
- GET    /api/sync  automations key (F-101)
- scripts/cron_scheduler.py main() (F-100)

All payload fields are opaque base64 blobs; real crypto round-trips are covered
separately by tests/crypto_roundtrip.mjs (CLAUDE.md §4.3).
"""

import base64
import importlib.util
import sqlite3
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path


from conftest import ApiClient, register_payload

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_SCRIPTS_DIR = Path(__file__).parent.parent / "scripts"


def _load_script(name: str):
    """Import scripts/<name>.py without installing it as a package."""
    if _SCRIPTS_DIR not in sys.path:
        sys.path.insert(0, str(_SCRIPTS_DIR))
    spec = importlib.util.spec_from_file_location(name, _SCRIPTS_DIR / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).rstrip(b"=").decode()


def _register(app, email: str) -> ApiClient:
    """Register a fresh user and return an authenticated ApiClient."""
    ac = ApiClient(app.test_client())
    resp = ac.post("/auth/register", register_payload(email))
    assert resp.status_code == 201, resp.get_json()
    return ac


def _automation_payload(
    *,
    interval_seconds: int = 3600,
    next_run: str = "2030-01-01T00:00:00+00:00",
    row_id: str | None = None,
    remind: bool = False,
) -> dict:
    """Minimal valid automation creation body."""
    body: dict = {
        "encrypted_payload": _b64("AUTO-RULE-PAYLOAD"),
        "nonce": _b64("AUTO-NONCE"),
        "interval_seconds": interval_seconds,
        "next_run": next_run,
    }
    if row_id is not None:
        body["id"] = row_id
    if remind:
        body["remind"] = True
    return body


# ---------------------------------------------------------------------------
# POST /api/automations
# ---------------------------------------------------------------------------


class TestAutomationCreate:
    def test_create_returns_201(self, app):
        """Happy path: create returns 201 and an id."""
        ac = _register(app, "create201@example.com")
        resp = ac.post("/api/automations", _automation_payload())
        assert resp.status_code == 201
        data = resp.get_json()
        assert "id" in data
        assert "updated_at" in data

    def test_create_stores_remind_false_by_default(self, app):
        """remind defaults to 0 when not provided."""
        ac = _register(app, "create-remind-default@example.com")
        resp = ac.post("/api/automations", _automation_payload())
        assert resp.status_code == 201
        row_id = resp.get_json()["id"]

        db_path = app.config["DATABASE_PATH"]
        conn = sqlite3.connect(db_path)
        try:
            row = conn.execute("SELECT remind FROM automations WHERE id = ?", (row_id,)).fetchone()
        finally:
            conn.close()
        assert row is not None
        assert row[0] == 0

    def test_create_stores_remind_true(self, app):
        """remind=True is stored as 1."""
        ac = _register(app, "create-remind-true@example.com")
        resp = ac.post("/api/automations", _automation_payload(remind=True))
        assert resp.status_code == 201
        row_id = resp.get_json()["id"]

        db_path = app.config["DATABASE_PATH"]
        conn = sqlite3.connect(db_path)
        try:
            row = conn.execute("SELECT remind FROM automations WHERE id = ?", (row_id,)).fetchone()
        finally:
            conn.close()
        assert row[0] == 1

    def test_idempotent_same_household_returns_200(self, app):
        """Posting the same id twice for the same household returns 200 on the second call."""
        ac = _register(app, "idem-same@example.com")
        row_id = str(uuid.uuid4())
        payload = _automation_payload(row_id=row_id)

        r1 = ac.post("/api/automations", payload)
        assert r1.status_code == 201

        r2 = ac.post("/api/automations", payload)
        assert r2.status_code == 200
        assert r2.get_json()["id"] == row_id

    def test_foreign_id_in_another_household_returns_409(self, app):
        """Using an id that belongs to a different household returns 409 id_conflict."""
        ac1 = _register(app, "hh-conflict-a@example.com")
        ac2 = _register(app, "hh-conflict-b@example.com")

        row_id = str(uuid.uuid4())
        r1 = ac1.post("/api/automations", _automation_payload(row_id=row_id))
        assert r1.status_code == 201

        r2 = ac2.post("/api/automations", _automation_payload(row_id=row_id))
        assert r2.status_code == 409
        assert r2.get_json()["error"] == "id_conflict"

    def test_interval_too_small_returns_400(self, app):
        """interval_seconds below MIN_INTERVAL (3600) is rejected."""
        ac = _register(app, "interval-small@example.com")
        resp = ac.post("/api/automations", _automation_payload(interval_seconds=3599))
        assert resp.status_code == 400

    def test_interval_too_large_returns_400(self, app):
        """interval_seconds above MAX_INTERVAL (31536000) is rejected."""
        ac = _register(app, "interval-large@example.com")
        resp = ac.post("/api/automations", _automation_payload(interval_seconds=31536001))
        assert resp.status_code == 400

    def test_interval_missing_returns_400(self, app):
        """A body without interval_seconds is rejected."""
        ac = _register(app, "interval-missing@example.com")
        body = _automation_payload()
        del body["interval_seconds"]
        resp = ac.post("/api/automations", body)
        assert resp.status_code == 400

    def test_next_run_missing_returns_400(self, app):
        """A body without next_run is rejected."""
        ac = _register(app, "nextrun-missing@example.com")
        body = _automation_payload()
        del body["next_run"]
        resp = ac.post("/api/automations", body)
        assert resp.status_code == 400

    def test_unauthenticated_returns_401(self, client):
        """Unauthenticated POST /api/automations returns 401.

        The CSRF middleware runs first; supply a valid double-submit token so the
        request reaches the auth check rather than being rejected at the CSRF gate.
        """
        ac = ApiClient(client)  # primes the nook_csrf cookie
        # Post without calling /auth/register first, so no session is established.
        resp = ac.post("/api/automations", _automation_payload())
        assert resp.status_code == 401

    def test_interval_exactly_min_accepted(self, app):
        """interval_seconds == 3600 (MIN_INTERVAL) is accepted."""
        ac = _register(app, "interval-min@example.com")
        resp = ac.post("/api/automations", _automation_payload(interval_seconds=3600))
        assert resp.status_code == 201

    def test_interval_exactly_max_accepted(self, app):
        """interval_seconds == 31536000 (MAX_INTERVAL) is accepted."""
        ac = _register(app, "interval-max@example.com")
        resp = ac.post("/api/automations", _automation_payload(interval_seconds=31536000))
        assert resp.status_code == 201


# ---------------------------------------------------------------------------
# PUT /api/automations/<id>
# ---------------------------------------------------------------------------


class TestAutomationUpdate:
    def _create(self, ac: ApiClient, **kw) -> str:
        resp = ac.post("/api/automations", _automation_payload(**kw))
        assert resp.status_code == 201
        return resp.get_json()["id"]

    def test_pause_sets_enabled_0(self, app):
        """PUT {enabled: false} stores enabled=0 in the database."""
        ac = _register(app, "pause@example.com")
        row_id = self._create(ac)
        resp = ac.put(f"/api/automations/{row_id}", {"enabled": False})
        assert resp.status_code == 200

        conn = sqlite3.connect(app.config["DATABASE_PATH"])
        try:
            row = conn.execute("SELECT enabled FROM automations WHERE id = ?", (row_id,)).fetchone()
        finally:
            conn.close()
        assert row[0] == 0

    def test_update_schedule(self, app):
        """PUT {interval_seconds, next_run} updates the schedule columns."""
        ac = _register(app, "update-sched@example.com")
        row_id = self._create(ac)

        new_interval = 7200
        new_next_run = "2031-06-01T12:00:00+00:00"
        resp = ac.put(
            f"/api/automations/{row_id}",
            {"interval_seconds": new_interval, "next_run": new_next_run},
        )
        assert resp.status_code == 200

        conn = sqlite3.connect(app.config["DATABASE_PATH"])
        try:
            row = conn.execute(
                "SELECT interval_seconds, next_run FROM automations WHERE id = ?", (row_id,)
            ).fetchone()
        finally:
            conn.close()
        assert row[0] == new_interval
        assert row[1] == new_next_run

    def test_update_payload_and_nonce(self, app):
        """PUT {encrypted_payload, nonce} updates the encrypted rule."""
        ac = _register(app, "update-payload@example.com")
        row_id = self._create(ac)

        new_payload = _b64("NEW-CIPHERTEXT")
        new_nonce = _b64("NEW-NONCE")
        resp = ac.put(
            f"/api/automations/{row_id}",
            {"encrypted_payload": new_payload, "nonce": new_nonce},
        )
        assert resp.status_code == 200

        conn = sqlite3.connect(app.config["DATABASE_PATH"])
        try:
            row = conn.execute(
                "SELECT encrypted_payload, nonce FROM automations WHERE id = ?", (row_id,)
            ).fetchone()
        finally:
            conn.close()
        assert row[0] == new_payload
        assert row[1] == new_nonce

    def test_empty_body_returns_400(self, app):
        """PUT with an empty body (no fields to update) returns 400."""
        ac = _register(app, "update-empty@example.com")
        row_id = self._create(ac)
        resp = ac.put(f"/api/automations/{row_id}", {})
        assert resp.status_code == 400

    def test_cross_household_returns_404(self, app):
        """A user from another household cannot update the row; returns 404."""
        ac1 = _register(app, "put-hh-a@example.com")
        ac2 = _register(app, "put-hh-b@example.com")

        row_id = self._create(ac1)
        resp = ac2.put(f"/api/automations/{row_id}", {"enabled": False})
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# DELETE /api/automations/<id>
# ---------------------------------------------------------------------------


class TestAutomationDelete:
    def _create(self, ac: ApiClient) -> str:
        resp = ac.post("/api/automations", _automation_payload())
        assert resp.status_code == 201
        return resp.get_json()["id"]

    def test_delete_soft_deletes(self, app):
        """DELETE sets deleted_at and enabled=0; the row remains in the DB."""
        ac = _register(app, "delete-soft@example.com")
        row_id = self._create(ac)

        resp = ac.delete(f"/api/automations/{row_id}")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["id"] == row_id
        assert data["deleted_at"] is not None

        conn = sqlite3.connect(app.config["DATABASE_PATH"])
        try:
            row = conn.execute(
                "SELECT deleted_at, enabled FROM automations WHERE id = ?", (row_id,)
            ).fetchone()
        finally:
            conn.close()
        assert row is not None, "Row must not be hard-deleted."
        assert row[0] is not None, "deleted_at must be set."
        assert row[1] == 0, "enabled must be 0 after soft delete."

    def test_delete_cross_household_returns_404(self, app):
        """A user from another household cannot delete the row; returns 404."""
        ac1 = _register(app, "del-hh-a@example.com")
        ac2 = _register(app, "del-hh-b@example.com")

        resp = ac1.post("/api/automations", _automation_payload())
        assert resp.status_code == 201
        row_id = resp.get_json()["id"]

        resp = ac2.delete(f"/api/automations/{row_id}")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# GET /api/sync  — automations key
# ---------------------------------------------------------------------------


class TestSyncAutomations:
    def test_sync_includes_automations_key(self, app):
        """GET /api/sync always returns an 'automations' key."""
        ac = _register(app, "sync-key@example.com")
        resp = ac.get("/api/sync")
        assert resp.status_code == 200
        assert "automations" in resp.get_json()

    def test_sync_returns_created_automation(self, app):
        """A created automation appears in the sync response with all schedule fields."""
        ac = _register(app, "sync-created@example.com")
        nr = "2030-07-01T00:00:00+00:00"
        r = ac.post("/api/automations", _automation_payload(interval_seconds=3600, next_run=nr))
        assert r.status_code == 201
        row_id = r.get_json()["id"]

        sync = ac.get("/api/sync").get_json()
        rows = {a["id"]: a for a in sync["automations"]}
        assert row_id in rows
        a = rows[row_id]
        assert a["interval_seconds"] == 3600
        assert a["next_run"] == nr
        assert a["last_run"] is None
        assert a["enabled"] == 1
        assert a["remind"] == 0

    def test_sync_automation_reflects_remind_flag(self, app):
        """remind is exposed verbatim in the sync row."""
        ac = _register(app, "sync-remind@example.com")
        r = ac.post("/api/automations", _automation_payload(remind=True))
        assert r.status_code == 201
        row_id = r.get_json()["id"]

        sync = ac.get("/api/sync").get_json()
        rows = {a["id"]: a for a in sync["automations"]}
        assert rows[row_id]["remind"] == 1

    def test_sync_soft_deleted_automation_included(self, app):
        """Soft-deleted automations still appear in a full sync (so deletions propagate)."""
        ac = _register(app, "sync-deleted@example.com")
        r = ac.post("/api/automations", _automation_payload())
        assert r.status_code == 201
        row_id = r.get_json()["id"]
        ac.delete(f"/api/automations/{row_id}")

        sync = ac.get("/api/sync").get_json()
        ids = [a["id"] for a in sync["automations"]]
        assert row_id in ids

    def test_sync_isolates_households(self, app):
        """Automations from one household do not appear in another household's sync."""
        ac1 = _register(app, "sync-iso-a@example.com")
        ac2 = _register(app, "sync-iso-b@example.com")

        r = ac1.post("/api/automations", _automation_payload())
        assert r.status_code == 201
        row_id = r.get_json()["id"]

        sync2 = ac2.get("/api/sync").get_json()
        ids = [a["id"] for a in sync2["automations"]]
        assert row_id not in ids


# ---------------------------------------------------------------------------
# scripts/cron_scheduler.py  main()
# ---------------------------------------------------------------------------


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _setup_user_and_automation(
    db_path: str,
    *,
    next_run_offset_seconds: int = -7200,
    interval_seconds: int = 3600,
    enabled: int = 1,
    remind: int = 0,
) -> tuple[str, str]:
    """Insert a bare user + household + automation directly into the DB.

    next_run_offset_seconds: relative to now (negative = in the past, positive = in the future).
    Returns (user_id, automation_id).
    """
    user_id = str(uuid.uuid4())
    household_id = str(uuid.uuid4())
    automation_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    now_iso = _iso(now)
    next_run = _iso(now + timedelta(seconds=next_run_offset_seconds))

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(
            "INSERT INTO users (id, email, auth_hash, kdf_salt, kdf_params, public_key, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, f"{user_id[:8]}@example.com", "hash", "salt", "{}", "pubkey", now_iso),
        )
        conn.execute(
            "INSERT INTO households (id, created_at) VALUES (?, ?)",
            (household_id, now_iso),
        )
        conn.execute(
            "INSERT INTO household_members "
            "(household_id, user_id, role, status, joined_at) VALUES (?, ?, 'owner', 'active', ?)",
            (household_id, user_id, now_iso),
        )
        conn.execute(
            "INSERT INTO automations "
            "(id, household_id, encrypted_payload, nonce, interval_seconds, next_run, "
            "last_run, enabled, remind, created_at, updated_at, deleted_at) "
            "VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, NULL)",
            (
                automation_id,
                household_id,
                _b64("CRON-PAYLOAD"),
                _b64("CRON-NONCE"),
                interval_seconds,
                next_run,
                enabled,
                remind,
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return user_id, automation_id


class TestCronScheduler:
    def test_missing_database_path_returns_2(self, monkeypatch):
        """main() returns 2 when DATABASE_PATH is not set."""
        monkeypatch.delenv("DATABASE_PATH", raising=False)
        cron = _load_script("cron_scheduler")
        result = cron.main()
        assert result == 2

    def test_fires_due_automation(self, app, monkeypatch):
        """main() fires an enabled past-due automation and returns 0."""
        db_path = app.config["DATABASE_PATH"]
        monkeypatch.setenv("DATABASE_PATH", db_path)
        monkeypatch.delenv("SMTP_HOST", raising=False)

        _user_id, auto_id = _setup_user_and_automation(
            db_path, next_run_offset_seconds=-7200, interval_seconds=3600
        )

        cron = _load_script("cron_scheduler")
        result = cron.main()
        assert result == 0

        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute(
                "SELECT next_run, last_run FROM automations WHERE id = ?", (auto_id,)
            ).fetchone()
        finally:
            conn.close()

        assert row["last_run"] is not None, "last_run must be stamped after firing."
        # next_run must be in the future
        now = datetime.now(timezone.utc)
        next_run_dt = datetime.fromisoformat(row["next_run"])
        assert next_run_dt > now, "next_run must be advanced to the future."

    def test_next_run_advanced_by_whole_interval(self, app, monkeypatch):
        """next_run advances by an exact multiple of interval_seconds from the old value."""
        db_path = app.config["DATABASE_PATH"]
        monkeypatch.setenv("DATABASE_PATH", db_path)
        monkeypatch.delenv("SMTP_HOST", raising=False)

        interval = 3600
        # Place next_run 2.5 intervals in the past so the script must skip at least twice.
        _user_id, auto_id = _setup_user_and_automation(
            db_path, next_run_offset_seconds=int(-2.5 * interval), interval_seconds=interval
        )

        # Record the old next_run before firing.
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            old_row = conn.execute(
                "SELECT next_run FROM automations WHERE id = ?", (auto_id,)
            ).fetchone()
        finally:
            conn.close()
        old_next_run = datetime.fromisoformat(old_row["next_run"])

        cron = _load_script("cron_scheduler")
        assert cron.main() == 0

        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            new_row = conn.execute(
                "SELECT next_run FROM automations WHERE id = ?", (auto_id,)
            ).fetchone()
        finally:
            conn.close()
        new_next_run = datetime.fromisoformat(new_row["next_run"])

        delta_seconds = (new_next_run - old_next_run).total_seconds()
        assert delta_seconds > 0, "next_run must advance."
        assert (
            delta_seconds % interval == 0
        ), f"Advance ({delta_seconds}s) must be a whole multiple of interval ({interval}s)."

    def test_disabled_automation_not_touched(self, app, monkeypatch):
        """A disabled automation (enabled=0) is not fired; next_run and last_run are unchanged."""
        db_path = app.config["DATABASE_PATH"]
        monkeypatch.setenv("DATABASE_PATH", db_path)
        monkeypatch.delenv("SMTP_HOST", raising=False)

        _user_id, auto_id = _setup_user_and_automation(
            db_path, next_run_offset_seconds=-7200, interval_seconds=3600, enabled=0
        )

        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            before = conn.execute(
                "SELECT next_run, last_run FROM automations WHERE id = ?", (auto_id,)
            ).fetchone()
            before_next_run = before["next_run"]
        finally:
            conn.close()

        cron = _load_script("cron_scheduler")
        assert cron.main() == 0

        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            after = conn.execute(
                "SELECT next_run, last_run FROM automations WHERE id = ?", (auto_id,)
            ).fetchone()
        finally:
            conn.close()

        assert (
            after["next_run"] == before_next_run
        ), "next_run must not change for disabled automation."
        assert after["last_run"] is None, "last_run must remain NULL for disabled automation."

    def test_future_automation_not_touched(self, app, monkeypatch):
        """An automation whose next_run is in the future is not fired."""
        db_path = app.config["DATABASE_PATH"]
        monkeypatch.setenv("DATABASE_PATH", db_path)
        monkeypatch.delenv("SMTP_HOST", raising=False)

        _user_id, auto_id = _setup_user_and_automation(
            db_path, next_run_offset_seconds=86400, interval_seconds=3600  # due in 1 day
        )

        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            before = conn.execute(
                "SELECT next_run, last_run FROM automations WHERE id = ?", (auto_id,)
            ).fetchone()
            before_next_run = before["next_run"]
        finally:
            conn.close()

        cron = _load_script("cron_scheduler")
        assert cron.main() == 0

        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            after = conn.execute(
                "SELECT next_run, last_run FROM automations WHERE id = ?", (auto_id,)
            ).fetchone()
        finally:
            conn.close()

        assert (
            after["next_run"] == before_next_run
        ), "next_run must not change for a future automation."
        assert after["last_run"] is None, "last_run must remain NULL for a future automation."

    def test_remind_automation_fires_without_smtp(self, app, monkeypatch, capsys):
        """remind=1 with SMTP unconfigured: main() still returns 0 and prints a skip message."""
        db_path = app.config["DATABASE_PATH"]
        monkeypatch.setenv("DATABASE_PATH", db_path)
        monkeypatch.delenv("SMTP_HOST", raising=False)
        monkeypatch.delenv("SMTP_FROM", raising=False)

        _user_id, auto_id = _setup_user_and_automation(
            db_path, next_run_offset_seconds=-3700, interval_seconds=3600, remind=1
        )

        cron = _load_script("cron_scheduler")
        result = cron.main()
        assert result == 0

        # Row must have been updated (fired).
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute(
                "SELECT last_run FROM automations WHERE id = ?", (auto_id,)
            ).fetchone()
        finally:
            conn.close()
        assert row["last_run"] is not None, "last_run must be set even when SMTP is unconfigured."

        # The cron must print something about firing / nudging.
        captured = capsys.readouterr()
        assert "fired" in captured.out

    def test_output_mentions_fired_count(self, app, monkeypatch, capsys):
        """main() prints a line mentioning the number of automations fired."""
        db_path = app.config["DATABASE_PATH"]
        monkeypatch.setenv("DATABASE_PATH", db_path)
        monkeypatch.delenv("SMTP_HOST", raising=False)

        _setup_user_and_automation(db_path, next_run_offset_seconds=-7200)

        cron = _load_script("cron_scheduler")
        cron.main()
        captured = capsys.readouterr()
        assert "fired" in captured.out

    def test_cron_returns_0_with_no_due_automations(self, app, monkeypatch):
        """main() returns 0 even when no automations are due."""
        db_path = app.config["DATABASE_PATH"]
        monkeypatch.setenv("DATABASE_PATH", db_path)
        monkeypatch.delenv("SMTP_HOST", raising=False)

        # Only a future automation exists.
        _setup_user_and_automation(db_path, next_run_offset_seconds=86400)

        cron = _load_script("cron_scheduler")
        assert cron.main() == 0
