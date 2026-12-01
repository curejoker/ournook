"""Send one test email using the app's SMTP settings (DEPLOYMENT.md smoke test).

Reads the same SMTP_* environment variables as the app and the cron scheduler, sends a
short content-free message, and prints exactly what happened. Run it on the server after
configuring email to prove delivery (and SPF/DKIM/DMARC) before relying on magic links,
invites, or reminders.

Usage: SMTP_HOST=... SMTP_FROM=... python scripts/send_test_email.py you@example.com
"""

import os
import smtplib
import ssl
import sys
from email.message import EmailMessage


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or "@" not in args[0]:
        print("usage: python scripts/send_test_email.py recipient@example.com", file=sys.stderr)
        return 2
    to = args[0]

    host = os.environ.get("SMTP_HOST", "")
    sender = os.environ.get("SMTP_FROM", "")
    if not host or not sender:
        print("SMTP_HOST and SMTP_FROM must be set (see .env.example)", file=sys.stderr)
        return 2
    port = int(os.environ.get("SMTP_PORT", "465"))
    use_ssl = os.environ.get("SMTP_USE_SSL", "true").strip().lower() in {"1", "true", "yes"}
    username = os.environ.get("SMTP_USERNAME", "")

    msg = EmailMessage()
    msg["From"] = f"{os.environ.get('SMTP_FROM_NAME', 'Nook')} <{sender}>"
    msg["To"] = to
    msg["Subject"] = "Nook test email"
    msg.set_content(
        "This is a test message from your Nook deployment. If you can read this, SMTP is "
        "configured correctly. Nook's real emails are content-free too: they never describe "
        "anything inside your household.\n"
    )

    mode = "SMTPS (implicit TLS)" if use_ssl else "SMTP + STARTTLS"
    print(f"connecting to {host}:{port} via {mode} as {username or '(no auth)'} ...")
    try:
        if use_ssl:
            with smtplib.SMTP_SSL(
                host, port, context=ssl.create_default_context(), timeout=10
            ) as s:
                if username:
                    s.login(username, os.environ.get("SMTP_PASSWORD", ""))
                s.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=10) as s:
                s.starttls(context=ssl.create_default_context())
                if username:
                    s.login(username, os.environ.get("SMTP_PASSWORD", ""))
                s.send_message(msg)
    except Exception as exc:  # noqa: BLE001 - this script's whole job is reporting failures
        print(f"FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"sent to {to}. Check the inbox (and the spam folder: verify SPF/DKIM/DMARC).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
