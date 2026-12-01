"""Test fixtures: a Flask app on a throwaway SQLite file and a CSRF-aware client.

The server treats every content field as an opaque blob, so the tests can stand in for the
browser's ciphertext with arbitrary base64 strings; the real crypto round-trips are covered
separately by tests/crypto_roundtrip.mjs (CLAUDE.md §4.3).
"""

import base64
import os
import uuid

import pytest

from app import create_app


@pytest.fixture()
def app(tmp_path):
    db_path = os.path.join(tmp_path, "test.db")
    application = create_app(
        overrides={
            "DATABASE_PATH": db_path,
            "SECRET_KEY": "test-secret",
            "IS_PRODUCTION": False,
            "SESSION_COOKIE_SECURE": False,  # the test client speaks plain HTTP
            "RATELIMIT_AUTH_PER_MINUTE": 1000,
            "ATTACHMENTS_PATH": os.path.join(tmp_path, "attachments"),
            "MAGIC_LINK_DEV_RETURN": True,
            "WEBAUTHN_RP_ID": "localhost",
            "WEBAUTHN_RP_NAME": "Nook test",
            "WEBAUTHN_ORIGIN": "http://localhost",
        }
    )
    application.testing = True
    return application


@pytest.fixture()
def client(app):
    return app.test_client()


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).rstrip(b"=").decode()


class ApiClient:
    """Wraps the Flask test client to carry the CSRF double-submit token automatically."""

    def __init__(self, client):
        self.client = client
        client.get("/healthz")  # primes the nook_csrf cookie

    def _csrf(self) -> str:
        cookie = self.client.get_cookie("nook_csrf")
        return cookie.value if cookie else ""

    def post(self, path, json):
        return self.client.post(path, json=json, headers={"X-Nook-CSRF": self._csrf()})

    def put(self, path, json):
        return self.client.put(path, json=json, headers={"X-Nook-CSRF": self._csrf()})

    def delete(self, path):
        return self.client.delete(path, headers={"X-Nook-CSRF": self._csrf()})

    def get(self, path):
        return self.client.get(path)


@pytest.fixture()
def api(client):
    return ApiClient(client)


def register_payload(email: str, marker: str = "CIPHERTEXT") -> dict:
    """A registration body with opaque, recognisable blobs (never real plaintext content)."""
    return {
        "email": email,
        "kdf_params": {"alg": "argon2id", "ops": 3, "mem": 67108864},
        "kdf_salt": _b64("salt-" + uuid.uuid4().hex),
        "public_key": _b64("pubkey-" + uuid.uuid4().hex),
        "auth_key": _b64("authkey-" + email),
        "wrapped_master_key": _b64(marker + "-master"),
        "mk_nonce": _b64("nonce-mk"),
        "wrapped_private_key": _b64(marker + "-private"),
        "pk_nonce": _b64("nonce-pk"),
        "sealed_household_key": _b64(marker + "-household"),
    }
