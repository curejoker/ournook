"""Email: authenticated SMTP via the subdomain mailbox. Content-free only (ADR-009).

The server cannot read household content, so it never describes it. Messages carry tokens
and generic text. See PLAN.md F-004, F-060..F-062, ARCHITECTURE.md §6.
"""

import smtplib
import ssl
from email.message import EmailMessage

from flask import current_app

SMTP_TIMEOUT_SECONDS = 10  # sends run inside request handlers; a wedged server must not hang them


def _send(to: str, subject: str, body: str) -> None:
    """Send a plain-text message over SMTP. Raises on failure.

    Login only happens when SMTP_USERNAME is set: cPanel submission needs auth, but a
    localhost relay does not, and an empty AUTH would be rejected outright."""
    cfg = current_app.config
    msg = EmailMessage()
    from_name = cfg.get("SMTP_FROM_NAME") or "Nook"
    msg["From"] = f"{from_name} <{cfg['SMTP_FROM']}>"
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)

    host, port = cfg["SMTP_HOST"], cfg["SMTP_PORT"]
    if cfg.get("SMTP_USE_SSL"):
        with smtplib.SMTP_SSL(
            host, port, context=ssl.create_default_context(), timeout=SMTP_TIMEOUT_SECONDS
        ) as s:
            if cfg.get("SMTP_USERNAME"):
                s.login(cfg["SMTP_USERNAME"], cfg["SMTP_PASSWORD"])
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=SMTP_TIMEOUT_SECONDS) as s:
            s.starttls(context=ssl.create_default_context())
            if cfg.get("SMTP_USERNAME"):
                s.login(cfg["SMTP_USERNAME"], cfg["SMTP_PASSWORD"])
            s.send_message(msg)


def is_configured() -> bool:
    cfg = current_app.config
    return bool(cfg.get("SMTP_HOST") and cfg.get("SMTP_FROM"))


def send_magic_link(to: str, url: str) -> None:
    """Send a content-free sign-in link. If SMTP is not configured (local dev), log it so
    the link is still reachable; callers must not expose the link in production responses."""
    subject = "Your Nook sign-in link"
    body = (
        "Someone asked to sign in to Nook with this email address.\n\n"
        f"Use this link within a few minutes to continue:\n{url}\n\n"
        "Open it in the same browser you requested it from. If this wasn't you, ignore this "
        "message; the link expires on its own and nothing changes.\n"
    )
    if is_configured():
        _send(to, subject, body)
    else:
        current_app.logger.warning("SMTP not configured; magic link (dev only): %s", url)


def send_invite(to: str, url: str) -> None:
    """Send a content-free household invite (ADR-009): the email names no household
    content, no members, and nothing the server cannot already see."""
    subject = "You're invited to join a household on Nook"
    body = (
        "Someone invited you to share a household on Nook, a private, end-to-end-encrypted "
        "household tracker.\n\n"
        f"Use this link to create your account and join:\n{url}\n\n"
        "After you register, a current member admits you from their device; that step shares "
        "the household's encryption key with you, and only you. If you weren't expecting "
        "this, ignore it; the invite expires on its own.\n"
    )
    if is_configured():
        _send(to, subject, body)
    else:
        current_app.logger.warning("SMTP not configured; invite link (dev only): %s", url)
