"""Email delivery tests (PLAN.md F-004, F-021, F-060, F-062; ADR-009).

A fake smtplib transport captures exactly what would hit the wire: connection mode
(SMTPS vs STARTTLS), timeouts, auth behaviour, and the full message. The hard guarantees
under test: emails are CONTENT-FREE (a token/url and fixed copy, never household content),
a wedged or failing SMTP server cannot break or hang the auth endpoints, and login is only
attempted when credentials exist.
"""

import importlib.util
import os
import smtplib
from pathlib import Path

import pytest
from conftest import ApiClient, register_payload

from app import create_app

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _load_script(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeSMTP:
    """Stands in for smtplib.SMTP / SMTP_SSL and records everything."""

    instances = []
    fail_on_send = False

    def __init__(self, host, port, context=None, timeout=None):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.starttls_called = False
        self.login_args = None
        self.sent = []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        self.starttls_called = True

    def login(self, username, password):
        self.login_args = (username, password)

    def send_message(self, msg):
        if FakeSMTP.fail_on_send:
            raise smtplib.SMTPDataError(554, b"rejected")
        self.sent.append(msg)


@pytest.fixture(autouse=True)
def fake_smtp(monkeypatch):
    FakeSMTP.instances = []
    FakeSMTP.fail_on_send = False
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    return FakeSMTP


def _smtp_app(tmp_path, **overrides):
    config = {
        "DATABASE_PATH": os.path.join(tmp_path, "mail.db"),
        "ATTACHMENTS_PATH": os.path.join(tmp_path, "attachments"),
        "SECRET_KEY": "test-secret",
        "IS_PRODUCTION": False,
        "SESSION_COOKIE_SECURE": False,
        "RATELIMIT_AUTH_PER_MINUTE": 1000,
        "MAGIC_LINK_DEV_RETURN": False,
        "SMTP_HOST": "smtp.test",
        "SMTP_PORT": 465,
        "SMTP_USE_SSL": True,
        "SMTP_USERNAME": "app@nook.test",
        "SMTP_PASSWORD": "hunter2",
        "SMTP_FROM": "app@nook.test",
        "SMTP_FROM_NAME": "Nook",
    }
    config.update(overrides)
    application = create_app(overrides=config)
    application.testing = True
    return application


# ---------- transport behaviour ----------


def test_magic_link_email_over_smtps(tmp_path, fake_smtp):
    app = _smtp_app(tmp_path)
    client = ApiClient(app.test_client())
    client.post("/auth/register", register_payload("mailee@example.com"))
    client.post("/auth/logout", {})

    resp = client.post("/auth/magic/request", {"email": "mailee@example.com"})
    assert resp.status_code == 200
    assert "dev_link" not in resp.get_json()

    assert len(fake_smtp.instances) == 1
    smtp = fake_smtp.instances[0]
    assert (smtp.host, smtp.port) == ("smtp.test", 465)
    assert smtp.timeout == 10  # a wedged server cannot hang the request handler
    assert smtp.starttls_called is False  # implicit TLS, no STARTTLS on top
    assert smtp.login_args == ("app@nook.test", "hunter2")

    [msg] = smtp.sent
    assert msg["To"] == "mailee@example.com"
    assert msg["From"] == "Nook <app@nook.test>"
    assert msg["Subject"] == "Your Nook sign-in link"
    body = msg.get_content()
    assert "/auth/magic/verify?token=" in body
    # Content-free (ADR-009): the link plus fixed copy; nothing about the household.
    assert "list" not in body.lower() and "item" not in body.lower()


def test_invite_email_over_starttls_without_auth(tmp_path, fake_smtp):
    app = _smtp_app(tmp_path, SMTP_USE_SSL=False, SMTP_PORT=587, SMTP_USERNAME="", SMTP_PASSWORD="")
    owner = ApiClient(app.test_client())
    owner.post("/auth/register", register_payload("owner@example.com"))

    resp = owner.post("/api/household/invite", {"email": "newbie@example.com"})
    assert resp.status_code == 200

    [smtp] = fake_smtp.instances
    assert (smtp.host, smtp.port) == ("smtp.test", 587)
    assert smtp.starttls_called is True
    assert smtp.login_args is None  # no credentials -> no AUTH attempt
    [msg] = smtp.sent
    assert msg["To"] == "newbie@example.com"
    assert msg["Subject"] == "You're invited to join a household on Nook"
    assert "?invite=" in msg.get_content()


def test_smtp_failure_does_not_break_auth_endpoints(tmp_path, fake_smtp):
    """Delivery problems are logged, never surfaced: the responses stay generic (and the
    magic token still exists, so a retry once SMTP recovers can succeed)."""
    app = _smtp_app(tmp_path)
    client = ApiClient(app.test_client())
    client.post("/auth/register", register_payload("flaky@example.com"))

    fake_smtp.fail_on_send = True
    invite = client.post("/api/household/invite", {"email": "friend@example.com"})
    assert invite.status_code == 200

    client.post("/auth/logout", {})
    magic = client.post("/auth/magic/request", {"email": "flaky@example.com"})
    assert magic.status_code == 200


def test_unconfigured_smtp_sends_nothing(tmp_path, fake_smtp):
    app = _smtp_app(tmp_path, SMTP_HOST="", SMTP_FROM="", MAGIC_LINK_DEV_RETURN=True)
    client = ApiClient(app.test_client())
    client.post("/auth/register", register_payload("dev@example.com"))
    client.post("/auth/logout", {})
    resp = client.post("/auth/magic/request", {"email": "dev@example.com"})
    assert resp.status_code == 200
    assert resp.get_json()["dev_link"]  # dev fallback still works
    assert fake_smtp.instances == []  # and no socket was ever opened


# ---------- cron nudges (F-062, F-084) ----------


def test_cron_nudge_is_content_free(tmp_path, fake_smtp, monkeypatch):
    app = _smtp_app(tmp_path)
    client = ApiClient(app.test_client())
    client.post("/auth/register", register_payload("sched@example.com"))
    client.post(
        "/api/automations",
        {
            "encrypted_payload": "T1BBUVVF",
            "nonce": "bm9uY2U",
            "interval_seconds": 604800,
            "next_run": "2026-06-01T00:00:00+00:00",
            "remind": True,
        },
    )

    monkeypatch.setenv("DATABASE_PATH", app.config["DATABASE_PATH"])
    monkeypatch.setenv("SMTP_HOST", "smtp.test")
    monkeypatch.setenv("SMTP_FROM", "app@nook.test")
    monkeypatch.setenv("SMTP_USERNAME", "app@nook.test")
    monkeypatch.setenv("SMTP_PASSWORD", "hunter2")
    scheduler = _load_script("cron_scheduler")
    assert scheduler.main([]) == 0

    [smtp] = fake_smtp.instances
    assert smtp.timeout == 10
    [msg] = smtp.sent
    assert msg["To"] == "sched@example.com"
    body = msg.get_content()
    # The server cannot read the rule, so the nudge must not pretend to (ADR-009).
    assert "due" in body and "cannot read" in body
    assert "T1BBUVVF" not in body


# ---------- the deployment smoke-test script ----------


def test_send_test_email_script(tmp_path, fake_smtp, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.test")
    monkeypatch.setenv("SMTP_FROM", "app@nook.test")
    monkeypatch.setenv("SMTP_USERNAME", "")
    script = _load_script("send_test_email")

    assert script.main(["not-an-email"]) == 2
    assert script.main(["me@example.com"]) == 0
    [smtp] = fake_smtp.instances
    assert smtp.login_args is None
    assert smtp.sent[0]["Subject"] == "Nook test email"

    monkeypatch.setenv("SMTP_HOST", "")
    assert script.main(["me@example.com"]) == 2

    fake_smtp.instances = []
    monkeypatch.setenv("SMTP_HOST", "smtp.test")
    fake_smtp.fail_on_send = True
    assert script.main(["me@example.com"]) == 1  # failures are reported, not swallowed
