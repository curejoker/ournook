"""The dev demo button (PLAN.md F-113) must only ever render on a non-production app with
the flag switched on. It signs in through the normal encrypted flows, so the server side
is just this gate."""

import os

from app import create_app

MARKER = b"data-dev-demo"


def _app(tmp_path, **overrides):
    config = {
        "DATABASE_PATH": os.path.join(tmp_path, "t.db"),
        "SECRET_KEY": "test-secret",
        "SESSION_COOKIE_SECURE": False,
        "ATTACHMENTS_PATH": os.path.join(tmp_path, "attachments"),
    }
    config.update(overrides)
    application = create_app(overrides=config)
    application.testing = True
    return application


def test_demo_button_hidden_by_default(client):
    assert MARKER not in client.get("/").data


def test_demo_button_shown_in_dev_with_flag(tmp_path):
    app = _app(tmp_path, IS_PRODUCTION=False, DEV_DEMO_BUTTON=True)
    assert MARKER in app.test_client().get("/").data


def test_demo_button_never_shown_in_production(tmp_path):
    app = _app(tmp_path, IS_PRODUCTION=True, DEV_DEMO_BUTTON=True)
    assert MARKER not in app.test_client().get("/").data
