"""Magic-link and passkey server tests (PLAN.md F-004, F-005, F-006).

The full WebAuthn ceremony needs a real authenticator, so these cover the server's half:
option generation, auth/scope checks, and that verification rejects bad input. The PRF wrap
crypto is covered separately in tests/crypto_roundtrip.mjs.
"""

from urllib.parse import urlsplit

from conftest import ApiClient, register_payload

from app import create_app


def _verify_path(dev_link: str) -> str:
    parts = urlsplit(dev_link)
    return f"{parts.path}?{parts.query}"


# ---------- magic link (F-004) ----------


def test_magic_link_round_trip(app):
    owner = ApiClient(app.test_client())
    owner.post("/auth/register", register_payload("mage@example.com"))

    requester = ApiClient(app.test_client())
    resp = requester.post("/auth/magic/request", {"email": "mage@example.com"})
    assert resp.status_code == 200
    dev_link = resp.get_json()["dev_link"]

    # The same browser (binding cookie present) consumes the link and gets a session.
    verified = requester.client.get(_verify_path(dev_link))
    assert verified.status_code == 302
    assert requester.get("/api/bootstrap").get_json()["user"]["email"] == "mage@example.com"

    # Single-use: a second verification fails.
    again = requester.client.get(_verify_path(dev_link))
    assert again.status_code == 302
    assert "magic=invalid" in again.headers["Location"]


def test_magic_link_is_browser_bound(app):
    owner = ApiClient(app.test_client())
    owner.post("/auth/register", register_payload("bound@example.com"))

    requester = ApiClient(app.test_client())
    dev_link = requester.post("/auth/magic/request", {"email": "bound@example.com"}).get_json()[
        "dev_link"
    ]

    # A different browser (no binding cookie) cannot use the link.
    other = ApiClient(app.test_client())
    resp = other.client.get(_verify_path(dev_link))
    assert resp.status_code == 302
    assert "magic=invalid" in resp.headers["Location"]
    assert other.get("/api/bootstrap").status_code == 401


def test_magic_request_unknown_email_is_generic(app):
    client = ApiClient(app.test_client())
    resp = client.post("/auth/magic/request", {"email": "nobody@example.com"})
    assert resp.status_code == 200
    assert "dev_link" not in resp.get_json()  # no link minted for a non-existent account


# ---------- passkeys (F-005, F-006) ----------


def test_passkey_register_options_requires_auth(api):
    assert api.post("/auth/passkey/register/options", {}).status_code == 401


def test_passkey_register_options_returns_challenge(api):
    api.post("/auth/register", register_payload("key@example.com"))
    resp = api.post("/auth/passkey/register/options", {})
    assert resp.status_code == 200
    options = resp.get_json()["options"]
    assert options["challenge"]
    assert options["rp"]["id"] == "localhost"


def test_passkey_register_verify_rejects_garbage(api):
    api.post("/auth/register", register_payload("key2@example.com"))
    api.post("/auth/passkey/register/options", {})  # primes the challenge
    resp = api.post("/auth/passkey/register/verify", {"credential": {"bogus": True}})
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "verification_failed"


def test_passkey_login_options_unknown_email_is_empty(api):
    resp = api.post("/auth/passkey/login/options", {"email": "ghost@example.com"})
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["options"]["allowCredentials"] == []
    assert body["prf"] == {}


def test_passkeys_unavailable_when_unconfigured(tmp_path):
    import os

    unconfigured = create_app(
        overrides={
            "DATABASE_PATH": os.path.join(tmp_path, "u.db"),
            "SECRET_KEY": "t",
            "IS_PRODUCTION": False,
            "SESSION_COOKIE_SECURE": False,
            "WEBAUTHN_RP_ID": "",
            "WEBAUTHN_ORIGIN": "",
        }
    )
    c = ApiClient(unconfigured.test_client())
    assert c.post("/auth/passkey/login/options", {"email": "a@b.c"}).status_code == 503
